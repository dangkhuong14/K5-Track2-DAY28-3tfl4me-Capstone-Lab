from prometheus_client import Gauge, Counter
from day28_common.metrics import step_counter
steps = step_counter()
cdc_delay = Gauge("day28_pipeline_cdc_delay_seconds", "CDC delay")
invalid = Counter("day28_pipeline_invalid_envelopes_total", "Invalid CDC envelopes")
