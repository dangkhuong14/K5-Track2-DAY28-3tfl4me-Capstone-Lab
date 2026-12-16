from pathlib import Path
from uuid import uuid4
import duckdb
import yaml
from fastapi import HTTPException
from app import storage

def run(scope="cdc", write_artifacts: bool = True):
    spec = yaml.safe_load(Path("/app/contracts/silver.yaml").read_text(encoding="utf-8"))
    checks = [c for c in spec["checks"] if c["scope"] == scope]
    failed = []
    with duckdb.connect() as con:
        for name in (("documents",) if scope == "docs" else ("accounts", "orders", "credit_requests")):
            con.register(name, storage.read("silver/" + name))
        for check in checks:
            count = con.execute(check["sql"]).fetchone()[0]
            if count:
                failed.append({"name": check["name"], "violations": count})
    run_id = str(uuid4())
    report = {"run_id": run_id, "checks": len(checks), "failed": failed}
    if write_artifacts:
        storage.artifact(f"contracts/{run_id}.json", report)
    if failed:
        if write_artifacts:
            storage.artifact(f"quarantine/{run_id}.json", report)
        raise HTTPException(422, report)
    return {"ok": True, "checks": len(checks)}
