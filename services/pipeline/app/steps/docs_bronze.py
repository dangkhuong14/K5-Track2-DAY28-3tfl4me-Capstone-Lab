import hashlib
import json
from pathlib import Path
import pyarrow as pa
from app import storage

def run():
    documents = json.loads(Path("/app/data/docs/documents.json").read_text(encoding="utf-8"))
    known = set()
    try:
        known = set(storage.read("bronze/documents")["sha256"].to_pylist())
    except storage.TableNotFoundError:
        pass
    rows, snapshot = [], []
    for doc in documents:
        content = json.dumps(doc,ensure_ascii=False,sort_keys=True)
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        snapshot.append(digest)
        if digest not in known:
            rows.append({"sha256":digest,"document_json":content})
            known.add(digest)
    if rows:
        storage.write("bronze/documents",pa.Table.from_pylist(rows),"append")
    storage.artifact("manifests/docs-source.json",snapshot)
    return {"changed":bool(rows),"rows":len(rows)}
