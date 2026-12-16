from datetime import datetime, timezone
from uuid import uuid4
from app.storage import artifact

def emit(step, run_id, event, rows=0):
    now = datetime.now(timezone.utc)
    artifact(f"lineage/{now:%Y%m%d}/{run_id}-{event}-{uuid4()}.json", {
        "eventType": event, "eventTime": now.isoformat(), "producer": "day28/pipeline",
        "schemaURL": "https://openlineage.io/spec/2-0-2/OpenLineage.json#/$defs/RunEvent",
        "run": {"runId": run_id}, "job": {"namespace": "day28", "name": step},
        "inputs": [], "outputs": [{"namespace": "s3://lake", "name": step,
        "facets": {"outputStatistics": {"_producer": "day28/pipeline",
        "_schemaURL": "https://openlineage.io/spec/facets/1-0-0/OutputStatisticsOutputDatasetFacet.json",
        "rowCount": rows}}}]})
