import json
import os
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta
from airflow import DAG
from airflow.exceptions import AirflowFailException
from airflow.operators.python import PythonOperator, ShortCircuitOperator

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

def bronze(**context):
    return invoke("cdc-to-bronze",**context)["changed"]

with DAG("cdc_pipeline",schedule="* * * * *",start_date=datetime(2026,1,1,tzinfo=timezone.utc),
         catchup=False,max_active_runs=1,default_args={"retries":2,"retry_delay":timedelta(seconds=10)}) as dag:
    start = ShortCircuitOperator(task_id="cdc_to_bronze",python_callable=bronze)
    previous = start
    for task_id,path in (("bronze_to_silver","bronze-to-silver"),("contract_check","contract-check"),
                         ("silver_to_gold","silver-to-gold"),("publish","publish")):
        task = PythonOperator(task_id=task_id,python_callable=invoke,op_kwargs={"path":path})
        previous >> task
        previous = task
