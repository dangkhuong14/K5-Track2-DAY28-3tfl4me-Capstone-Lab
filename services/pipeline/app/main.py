from threading import Lock
from uuid import uuid4
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import Response
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from app.auth import authenticate
from app import lineage, metrics
from app.steps import bronze, silver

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
        lineage.emit(step, run_id, "START")
        try:
            result = function()
            lineage.emit(step, run_id, "COMPLETE", result.get("rows", 0))
            metrics.steps.labels(step, "ok" if result.get("changed", True) else "noop").inc()
            return result
        except Exception:
            metrics.steps.labels(step, "fail").inc()
            lineage.emit(step, run_id, "FAIL")
            raise HTTPException(500, "Pipeline step failed; inspect lineage")

@app.post("/steps/bronze", dependencies=[Depends(authenticate)])
@app.post("/steps/cdc-to-bronze", dependencies=[Depends(authenticate)])
def cdc_to_bronze():
    return execute("bronze", bronze.run)

@app.post("/steps/silver", dependencies=[Depends(authenticate)])
@app.post("/steps/bronze-to-silver", dependencies=[Depends(authenticate)])
def bronze_to_silver():
    return execute("silver", silver.run)
