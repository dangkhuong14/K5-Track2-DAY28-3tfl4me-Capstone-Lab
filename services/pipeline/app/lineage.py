from datetime import datetime, timezone
from uuid import uuid4
from app.storage import artifact

CDC = [("s3://lake", "silver/" + name) for name in ("accounts", "orders", "credit_requests")]
GOLD = [("s3://lake", "gold/" + name) for name in ("account_facts", "region_summary")]
DATASETS = {
    "bronze": ([("kafka://kafka:9092", name) for name in ("vin.crm.accounts", "vin.erp.orders", "vin.erp.credit_requests")], [("s3://lake", "bronze/cdc")]),
    "silver": ([("s3://lake", "bronze/cdc")], CDC),
    "contract": (CDC, [("s3://artifacts", "contracts")]),
    "gold": (CDC, GOLD),
    "publish": (GOLD, [("postgresql://postgres:5432/capstone", "serving.account_features"), ("s3://artifacts", "manifests/latest.json")]),
    "docs_bronze": ([("file:///app", "data/docs/documents.json")], [("s3://lake", "bronze/documents")]),
    "docs_silver": ([("s3://lake", "bronze/documents")], [("s3://lake", "silver/documents")]),
    "docs_contract": ([("s3://lake", "silver/documents")], [("s3://artifacts", "contracts")]),
    "docs_embed": ([("s3://lake", "silver/documents")], [("http://qdrant:6333", "qdrant/docs")]),
}

def emit(step, run_id, event, inputs, outputs, rows=0, counts=None):
    now = datetime.now(timezone.utc)
    datasets = []
    for namespace, name in outputs:
        dataset = {"namespace": namespace, "name": name}
        if event == "COMPLETE":
            dataset["facets"] = {"outputStatistics": {"_producer": "day28/pipeline",
                "_schemaURL": "https://openlineage.io/spec/facets/1-0-0/OutputStatisticsOutputDatasetFacet.json",
                "rowCount": (counts or {}).get(name.rsplit("/", 1)[-1], rows)}}
        datasets.append(dataset)
    artifact(f"lineage/{now:%Y%m%d}/{run_id}-{event}-{uuid4()}.json", {
        "eventType": event, "eventTime": now.isoformat(), "producer": "day28/pipeline",
        "schemaURL": "https://openlineage.io/spec/2-0-2/OpenLineage.json#/$defs/RunEvent",
        "run": {"runId": run_id}, "job": {"namespace": "day28", "name": step},
        "inputs": [{"namespace": namespace, "name": name} for namespace, name in inputs],
        "outputs": datasets})
