import json
import pyarrow as pa
from app import storage

def run():
    snapshot = json.loads(storage.s3().get_object(Bucket="artifacts",Key="manifests/docs-source.json")["Body"].read())
    rows = {}
    for row in storage.read("bronze/documents").to_pylist():
        if row["sha256"] in snapshot:
            doc = json.loads(row["document_json"])
            rows[doc["id"]] = {"doc_id":doc["id"],**{k:doc.get(k) for k in ("title","category","min_role","content")}}
    schema = pa.schema([(k,pa.string()) for k in ("doc_id","title","category","min_role","content")])
    storage.write("silver/documents",pa.Table.from_pylist(list(rows.values()),schema=schema))
    return {"changed":True,"rows":len(rows)}
