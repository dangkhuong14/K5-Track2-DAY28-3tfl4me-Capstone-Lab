import json
import os
import time
from datetime import datetime, timezone
import psycopg
from fastapi import HTTPException
from app import storage, metrics
from app.steps import contract

def publication():
    try:
        return json.loads(storage.s3().get_object(Bucket="artifacts",Key="manifests/latest.json")["Body"].read())
    except storage.s3().exceptions.NoSuchKey:
        raise HTTPException(404, "No publication")

def run():
    contract.run(write_artifacts=False)
    source = json.loads(storage.s3().get_object(Bucket="artifacts",Key="manifests/gold-source.json")["Body"].read())
    if source != {n:storage.delta("silver/"+n).version() for n in ("accounts","orders","credit_requests")}:
        raise HTTPException(409, "Rebuild Gold from current Silver")
    table = storage.delta("gold/account_facts")
    version = table.version()
    rows = table.to_pyarrow_table().to_pylist()
    with psycopg.connect(host="postgres",dbname="capstone",user="ingest",password=os.environ["INGEST_DB_PASSWORD"]) as conn:
        with conn.cursor() as cur:
            cur.executemany("""INSERT INTO serving.account_features
                (account_id,credit_vnd,confirmed_orders,confirmed_total_vnd,open_requests,gold_version)
                VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(account_id) DO UPDATE SET
                credit_vnd=excluded.credit_vnd,confirmed_orders=excluded.confirmed_orders,
                confirmed_total_vnd=excluded.confirmed_total_vnd,open_requests=excluded.open_requests,
                gold_version=excluded.gold_version,updated_at=now()""",
                [(r["account_id"],r["credit_vnd"],r["confirmed_orders"],r["confirmed_total_vnd"],r["open_requests"],version) for r in rows])
            cur.execute("DELETE FROM serving.account_features WHERE NOT (account_id = ANY(%s))",([r["account_id"] for r in rows],))
        manifest = {"gold_version":version,"region_summary_version":storage.delta("gold/region_summary").version(),
                    "bronze_version":storage.delta("bronze/cdc").version(),
                    "published_at":datetime.now(timezone.utc).isoformat(),"cdc_delay":metrics.get_cdc_delay()}
        storage.artifact("manifests/latest.json",manifest)
    metrics.gold_version.set(version)
    metrics.published.set(time.time())
    return {"changed":True,"rows":len(rows),**manifest}
