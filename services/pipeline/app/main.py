from threading import Lock
from uuid import uuid4
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import Response
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from app.auth import authenticate
from app import lineage, metrics, storage
from app.steps import bronze, silver, contract, gold, publish
from app.steps import docs_bronze, docs_silver, docs_contract, docs_embed

app = FastAPI()
lock = Lock()

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/metrics")
def prometheus():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

def execute(step, function):
    with lock:
        run_id = str(uuid4())
        inputs, outputs = lineage.DATASETS[step]
        lineage.emit(step, run_id, "START", inputs, outputs)
        try:
            result = function()
            lineage.emit(step, run_id, "COMPLETE", inputs, outputs, result.get("rows", 0), result.get("tables"))
            metrics.steps.labels(step, "ok" if result.get("changed", True) else "noop").inc()
            return result
        except Exception as exc:
            metrics.steps.labels(step, "fail").inc()
            lineage.emit(step, run_id, "FAIL", inputs, outputs)
            if isinstance(exc, HTTPException):
                raise
            raise HTTPException(500, "Pipeline step failed; inspect lineage")

@app.post("/steps/bronze", dependencies=[Depends(authenticate)])
@app.post("/steps/cdc-to-bronze", dependencies=[Depends(authenticate)])
def cdc_to_bronze():
    return execute("bronze", bronze.run)

@app.post("/steps/silver", dependencies=[Depends(authenticate)])
@app.post("/steps/bronze-to-silver", dependencies=[Depends(authenticate)])
def bronze_to_silver():
    return execute("silver", silver.run)

def register_step(path, step, function):
    def endpoint():
        return execute(step, function)
    app.post("/steps/"+path, dependencies=[Depends(authenticate)])(endpoint)

for path, step, function in (("contract-check","contract",contract.run),
    ("silver-to-gold","gold",gold.run),("publish","publish",publish.run),
    ("contract","contract",contract.run),("gold","gold",gold.run)):
    register_step(path, step, function)

for step, function in (("docs_bronze",docs_bronze.run),("docs_silver",docs_silver.run),
                        ("docs_contract",docs_contract.run),("docs_embed",docs_embed.run)):
    register_step(step.replace("_","-"),step,function)
    register_step(step,step,function)

@app.get("/publication", dependencies=[Depends(authenticate)])
def publication():
    return publish.publication()

def published_rows(name):
    from deltalake import DeltaTable
    manifest = publish.publication()
    version = manifest["gold_version" if name=="account_facts" else "region_summary_version"]
    return manifest, DeltaTable("s3://lake/gold/"+name,version=version,storage_options=storage.options()).to_pyarrow_table().to_pylist()

@app.get("/facts/{account_id}", dependencies=[Depends(authenticate)])
def facts(account_id: str):
    manifest, rows = published_rows("account_facts")
    for row in rows:
        if row["account_id"]==account_id:
            return {**row,"gold_version":manifest["gold_version"]}
    raise HTTPException(404,"Account not found")

@app.get("/gold/region_summary", dependencies=[Depends(authenticate)])
def regions():
    manifest, rows = published_rows("region_summary")
    return {"gold_version":manifest["gold_version"],"rows":rows}

@app.get("/tables", dependencies=[Depends(authenticate)])
def tables():
    result = []
    for name in ("bronze/cdc","silver/accounts","silver/orders","silver/credit_requests","silver/documents","gold/account_facts","gold/region_summary"):
        try:
            table = storage.delta(name)
            result.append({"name":name,"version":table.version(),"rows":table.to_pyarrow_table().num_rows})
        except storage.TableNotFoundError:
            pass
    return {"tables":result}

@app.get("/lineage/events", dependencies=[Depends(authenticate)])
def events(limit: int = 20):
    import json
    client = storage.s3()
    objects = []
    for page in client.get_paginator("list_objects_v2").paginate(Bucket="artifacts",Prefix="lineage/"):
        objects.extend(page.get("Contents",[]))
    objects.sort(key=lambda obj:obj["LastModified"],reverse=True)
    return {"events":[json.loads(client.get_object(Bucket="artifacts",Key=obj["Key"])["Body"].read()) for obj in objects[:max(1,min(limit,100))]]}
