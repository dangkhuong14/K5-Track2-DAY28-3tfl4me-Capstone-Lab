from datetime import datetime, timezone, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator
import json
import os
import urllib.request
import urllib.error
from airflow.exceptions import AirflowFailException

def invoke(path, **context):
    request = urllib.request.Request("http://pipeline:8000/steps/"+path,
        data=json.dumps({"airflow_run_id":context["run_id"]}).encode("utf-8"),
        headers={"Content-Type":"application/json","Authorization":"Bearer "+os.environ["PIPELINE_TOKEN"]})
    try:
        with urllib.request.urlopen(request,timeout=180) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code==422:
            raise AirflowFailException("Data contract violation: HTTP 422") from None
        raise RuntimeError(f"Pipeline returned HTTP {exc.code}") from None

with DAG("docs_pipeline",schedule="*/10 * * * *",start_date=datetime(2026,1,1,tzinfo=timezone.utc),
         catchup=False,max_active_runs=1,default_args={"retries":2,"retry_delay":timedelta(seconds=10)}) as dag:
    previous = None
    for step in ("docs_bronze","docs_silver","docs_contract","docs_embed"):
        task = PythonOperator(task_id=step,python_callable=invoke,op_kwargs={"path":step.replace("_","-")})
        if previous is not None:
            previous >> task
        previous = task
