from prometheus_client import Gauge, Counter
from day28_common.metrics import step_counter
steps = step_counter()
cdc_delay = Gauge("day28_pipeline_cdc_delay_seconds", "CDC delay")
invalid = Counter("day28_pipeline_invalid_envelopes_total", "Invalid CDC envelopes")
gold_version = Gauge("day28_pipeline_gold_version", "Published Gold version")
published = Gauge("day28_pipeline_published_seconds", "Last publish timestamp")
last_publish = Gauge("day28_pipeline_last_publish_timestamp_seconds", "Last publish timestamp")
