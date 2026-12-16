from prometheus_client import Counter

def step_counter():
    counter = Counter("day28_pipeline_steps_total", "Step outcomes", ["step", "outcome"])
    for step in ("bronze", "silver", "contract", "gold", "publish", "docs_bronze", "docs_silver", "docs_contract", "docs_embed"):
        for outcome in ("ok", "noop", "fail"):
            counter.labels(step, outcome).inc(0)
    return counter
