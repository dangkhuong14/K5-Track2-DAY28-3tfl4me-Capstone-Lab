import json
import re
import time
import pyarrow as pa
from confluent_kafka import Consumer, TopicPartition
from app import storage, metrics

TOPICS = ["vin.crm.accounts", "vin.erp.orders", "vin.erp.credit_requests"]
SCHEMA = pa.schema([("topic", pa.string()), ("offset_id", pa.int64()), ("key_id", pa.string()),
                    ("op", pa.string()), ("after_json", pa.string()), ("source_ms", pa.int64())])

def run():
    offsets = {}
    current_bronze_version = None
    try:
        current_bronze_version = storage.delta("bronze/cdc").version()
        for row in storage.read("bronze/cdc").to_pylist():
            offsets[row["topic"]] = max(offsets.get(row["topic"], -1), row["offset_id"])
    except storage.TableNotFoundError:
        pass
    consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "day28-stateless",
                         "enable.auto.commit": False, "enable.auto.offset.store": False})
    rows = []
    try:
        ends = {t: consumer.get_watermark_offsets(TopicPartition(t, 0), timeout=10)[1] for t in TOPICS}
        positions = {t: offsets.get(t, -1) + 1 for t in TOPICS}
        consumer.assign([TopicPartition(t, 0, positions[t]) for t in TOPICS])
        deadline = time.monotonic() + 45
        while any(positions[t] < ends[t] for t in TOPICS):
            if time.monotonic() > deadline:
                raise TimeoutError("Kafka batch timeout")
            msg = consumer.poll(1)
            if msg is None:
                continue
            if msg.error():
                raise RuntimeError("Kafka consumption failed")
            positions[msg.topic()] = msg.offset() + 1
            if msg.offset() >= ends[msg.topic()]:
                continue
            try:
                key = json.loads(msg.key())["id"]
                envelope = json.loads(msg.value()) if msg.value() else None
                if envelope is not None and (not isinstance(envelope, dict) or not isinstance(envelope.get("source", {}), dict)):
                    raise ValueError("Invalid envelope")
                prefix = dict(zip(TOPICS, ("C", "O", "R")))[msg.topic()]
                if not re.fullmatch(prefix + r"-[0-9]+", key):
                    raise ValueError("Invalid key")
                op = envelope["op"] if envelope else "t"
                after = envelope.get("after") if envelope else None
                if op not in ("c", "u", "r", "d", "t"):
                    raise ValueError("Invalid op")
                if op in ("c", "u", "r") and (not isinstance(after, dict) or after.get("id") != key):
                    raise ValueError("Invalid after")
                source_ms = int((envelope or {}).get("source", {}).get("ts_ms") or 0)
                rows.append(dict(topic=msg.topic(), offset_id=msg.offset(), key_id=key, op=op,
                                 after_json=json.dumps(after, ensure_ascii=False) if after else None, source_ms=source_ms))
            except (ValueError, KeyError, TypeError):
                storage.artifact(f"quarantine/bronze/{msg.topic()}/{msg.offset()}.json",
                                 {"topic": msg.topic(), "offset_id": msg.offset(), "error": "Invalid CDC envelope"})
                metrics.invalid.inc()
                rows.append(dict(topic=msg.topic(), offset_id=msg.offset(), key_id=None,
                                 op="x", after_json=None, source_ms=0))
    finally:
        consumer.close()
    if rows:
        storage.write("bronze/cdc", pa.Table.from_pylist(rows, schema=SCHEMA), "append")
        current_bronze_version = storage.delta("bronze/cdc").version()
        stamps = [r["source_ms"] for r in rows if r["source_ms"]]
        if stamps:
            metrics.set_cdc_delay(max(0, time.time() - max(stamps) / 1000))
    try:
        manifest = json.loads(storage.s3().get_object(Bucket="artifacts", Key="manifests/latest.json")["Body"].read())
        last_published_bronze_version = manifest.get("bronze_version", -1)
    except storage.s3().exceptions.NoSuchKey:
        last_published_bronze_version = -1
    changed = bool(rows) or (current_bronze_version is not None and current_bronze_version > last_published_bronze_version)
    return {"changed": changed, "rows_appended": len(rows), "rows": len(rows)}
