"""Exercise the real scheduled lakehouse and save redacted CP3 evidence."""
import json
import runpy
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
bootstrap = runpy.run_path(str(ROOT / "scripts/bootstrap.py"))
env = bootstrap["host_env"]()
lines = ["CP3 lakehouse verification " + datetime.now(timezone.utc).isoformat()]

def record(message):
    for name,value in env.items():
        if value and any(word in name for word in ("PASSWORD","TOKEN","KEY")):
            message = message.replace(value,"[REDACTED]")
    lines.append(message)
    print(message,flush=True)
    (ROOT / "evidence/cp3-lakehouse.txt").write_text(chr(10).join(lines)+chr(10),encoding="utf-8")

def api(path, data=None, base="http://127.0.0.1:28116", headers=None):
    req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode("utf-8"),
        headers={"Content-Type":"application/json",**(headers if headers is not None else {"Authorization":"Bearer "+env["PIPELINE_TOKEN"]})})
    with urllib.request.urlopen(req,timeout=180) as response:
        return json.load(response)

def sql(statement):
    result=subprocess.run(["docker","compose","exec","-T","postgres","psql","-X","-qAt","-v","ON_ERROR_STOP=1","-U","postgres","-d","capstone"],
        input=statement,encoding="utf-8",capture_output=True,check=True)
    return result.stdout.strip()

def wait(predicate,timeout=120):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if predicate():
            return
        time.sleep(2)
    raise TimeoutError("Verification condition timed out")

def publication():
    return api("/publication")["gold_version"]

def af(path,data=None,method=None):
    return bootstrap["airflow"](env,path,data,method)

def pause(value):
    af("/dags/cdc_pipeline",{"is_paused":value},"PATCH")
    if value:
        wait(lambda: not any(r["state"] in ("running","queued") for r in af("/dags/cdc_pipeline/dagRuns?limit=100&order_by=-execution_date")["dag_runs"]),180)

def trigger(dag="cdc_pipeline"):
    run_id="verify__"+str(uuid4())
    af("/dags/"+dag+"/dagRuns",{"dag_run_id":run_id})
    af("/dags/"+dag,{"is_paused":False},"PATCH")
    return run_id

def finish(run_id,expected="success",dag="cdc_pipeline"):
    path="/dags/"+dag+"/dagRuns/"+run_id
    wait(lambda: af(path)["state"] in ("success","failed"),240)
    assert af(path)["state"]==expected
    return {t["task_id"]:t["state"] for t in af(path+"/taskInstances")["task_instances"]}

def artifact_keys(prefix):
    code="from app.storage import s3; import json; print(json.dumps([o['Key'] for p in s3().get_paginator('list_objects_v2').paginate(Bucket='artifacts',Prefix="+repr(prefix)+") for o in p.get('Contents',[])]))"
    return json.loads(subprocess.check_output(["docker","compose","exec","-T","pipeline","python","-c",code],encoding="utf-8"))

def main():
    account=json.loads(sql("SELECT row_to_json(a) FROM (SELECT id,credit_vnd,segment FROM crm.accounts WHERE segment='sme' ORDER BY id LIMIT 1) a;"))
    account_id=account["id"]
    original=account["credit_vnd"]
    temporary="C-"+str(int(uuid4().hex[:12],16))
    initial_count=int(sql("SELECT count(*) FROM crm.accounts;"))
    try:
        pause(False)
        version=publication()
        changed=original-1000000 if original>=1000000 else original+1000000
        started=time.monotonic()
        sql(f"UPDATE crm.accounts SET credit_vnd={changed},updated_at=now() WHERE id='{account_id}';")
        wait(lambda: publication()>version and api("/facts/"+account_id)["credit_vnd"]==changed,120)
        record(f"PASS 1 source update: gold_version {version}->{publication()}, facts updated in {time.monotonic()-started:.1f}s")
        sql(f"UPDATE crm.accounts SET credit_vnd={original},updated_at=now() WHERE id='{account_id}';")
        wait(lambda: api("/facts/"+account_id)["credit_vnd"]==original,120)
        pause(True)
        version=publication()
        before=set(artifact_keys("quarantine/"))
        sql(f"UPDATE crm.accounts SET credit_vnd=401000000,updated_at=now() WHERE id='{account_id}';")
        time.sleep(3)
        run_id=trigger()
        tasks=finish(run_id,"failed")
        assert tasks["contract_check"]=="failed" and tasks["silver_to_gold"]=="upstream_failed"
        assert publication()==version
        created=set(artifact_keys("quarantine/"))-before
        assert created
        record(f"PASS 2 over-cap: run={run_id}, contract_check=failed, silver_to_gold=upstream_failed, Gold unchanged={version}, quarantine={len(created)}")
        pause(True)
        sql(f"UPDATE crm.accounts SET credit_vnd={original},updated_at=now() WHERE id='{account_id}';")
        time.sleep(3)
        run_id=trigger()
        finish(run_id)
        assert publication()>version
        record(f"PASS 2 recovery: run={run_id} success, gold_version={publication()}")
        pause(True)
        sql(f"INSERT INTO crm.accounts(id,display_name,region,segment,status,credit_vnd) VALUES ('{temporary}','CP3 temporary','HN','sme','active',1000000);")
        time.sleep(3)
        finish(trigger())
        assert api("/facts/"+temporary)["account_id"]==temporary
        pause(True)
        sql(f"DELETE FROM crm.accounts WHERE id='{temporary}';")
        time.sleep(3)
        finish(trigger())
        try:
            api("/facts/"+temporary)
            raise AssertionError("Deleted account still published")
        except urllib.error.HTTPError as exc:
            assert exc.code==404
        assert int(sql("SELECT count(*) FROM crm.accounts;"))==initial_count
        record(f"PASS 3 temporary account insert/delete: facts=404, original accounts untouched={initial_count}")
        def bronze_count():
            return next(t["rows"] for t in api("/tables")["tables"] if t["name"]=="bronze/cdc")
        count=bronze_count()
        for _ in range(2):
            result=api("/steps/cdc-to-bronze",{})
            assert result["changed"] is False and result["rows_appended"]==0
            assert bronze_count()==count
        record(f"PASS 4 replay twice: changed=false, bronze rows unchanged={count}")
        docs_run=trigger("docs_pipeline")
        finish(docs_run,dag="docs_pipeline")
        vector=api("/v1/embeddings",{"model":"embed","input":["Ai được phê duyệt hạn mức tín dụng?"]},
            base="http://127.0.0.1:28108",headers={"Authorization":"Bearer "+env["VK_PIPELINE"]})["data"][0]["embedding"]
        assert len(vector)==384
        query={"vector":vector,"limit":3,"with_payload":True,"filter":{"must":[{"key":"min_role","match":{"value":"viewer"}}]}}
        points=api("/collections/docs/points/search",query,base="http://127.0.0.1:28107",headers={"api-key":env["QDRANT_API_KEY"]})["result"]
        assert any(p["payload"]["category"]=="credit" for p in points)
        assert all(p["payload"]["min_role"]=="viewer" for p in points)
        count=api("/collections/docs",base="http://127.0.0.1:28107",headers={"api-key":env["QDRANT_API_KEY"]})["result"]["points_count"]
        assert count>=40
        record(f"PASS 5 semantic search: 384 dimensions, points={count}, viewer-only top3="+str([p["payload"]["doc_id"] for p in points])+f", docs DAG={docs_run} success")
        assert artifact_keys("lineage/")
        record("PASS lineage artifacts exist; all five PHASES checks passed")
    finally:
        sql(f"UPDATE crm.accounts SET credit_vnd={original},updated_at=now() WHERE id='{account_id}'; DELETE FROM crm.accounts WHERE id='{temporary}';")
        pause(False)

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        record("FAIL CP3: "+type(exc).__name__)
        raise SystemExit(1) from None
