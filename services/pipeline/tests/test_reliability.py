"""Regression checks for consumed offsets and publication rollback."""
import json
import unittest
from unittest.mock import MagicMock, patch
import pyarrow as pa
from app.steps import bronze, publish


class ReliabilityTests(unittest.TestCase):
    def bronze_run(self, current, published, messages=()):
        consumer = MagicMock()
        consumer.get_watermark_offsets.return_value = (0, 1 if messages else 0)
        consumer.poll.side_effect = messages
        delta = MagicMock()
        delta.version.return_value = current
        client = MagicMock()
        client.get_object.return_value = {"Body": MagicMock(read=lambda: json.dumps({"bronze_version": published}).encode("utf-8"))}
        with patch.object(bronze, "Consumer", return_value=consumer), \
             patch.object(bronze.storage, "delta", return_value=delta), \
             patch.object(bronze.storage, "read", return_value=pa.Table.from_pylist([], schema=bronze.SCHEMA)), \
             patch.object(bronze.storage, "s3", return_value=client), \
             patch.object(bronze.storage, "artifact") as artifact, \
             patch.object(bronze.storage, "write") as write:
            result = bronze.run()
            return result, artifact, write

    def test_unpublished_bronze_retries_without_new_events(self):
        result, _, _ = self.bronze_run(5, 4)
        self.assertTrue(result["changed"])
        self.assertEqual(result["rows_appended"], 0)

    def test_published_bronze_is_noop(self):
        result, _, _ = self.bronze_run(5, 5)
        self.assertFalse(result["changed"])

    def test_invalid_messages_persist_offsets(self):
        messages = []
        for topic in bronze.TOPICS:
            message = MagicMock()
            message.topic.return_value = topic
            message.offset.return_value = 0
            message.error.return_value = None
            message.key.return_value = b"invalid-json"
            messages.append(message)
        result, artifact, write = self.bronze_run(6, 5, messages)
        self.assertEqual(artifact.call_count, 3)
        markers = write.call_args.args[1].to_pylist()
        self.assertEqual(len(markers), 3)
        self.assertTrue(all(r["op"] == "x" and r["after_json"] is None and r["offset_id"] == 0 for r in markers))
        self.assertEqual(result["rows_appended"], 3)

    def test_manifest_failure_rolls_back_postgres(self):
        client = MagicMock()
        source = {n: 5 for n in ("accounts", "orders", "credit_requests")}
        client.get_object.return_value = {"Body": MagicMock(read=lambda: json.dumps(source).encode("utf-8"))}
        delta = MagicMock()
        delta.version.return_value = 5
        delta.to_pyarrow_table.return_value.to_pylist.return_value = []
        transaction = MagicMock()
        with patch.object(publish.contract, "run"), \
             patch.object(publish.storage, "s3", return_value=client), \
             patch.object(publish.storage, "delta", return_value=delta), \
             patch.object(publish.storage, "artifact", side_effect=RuntimeError("MinIO unavailable")), \
             patch.object(publish.psycopg, "connect", return_value=transaction), \
             patch.dict(publish.os.environ, {"INGEST_DB_PASSWORD": "test-only"}):
            with self.assertRaisesRegex(RuntimeError, "MinIO unavailable"):
                publish.run()
        self.assertIs(transaction.__exit__.call_args.args[0], RuntimeError)


if __name__ == "__main__":
    unittest.main()
