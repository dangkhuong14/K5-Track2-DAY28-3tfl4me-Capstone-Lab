import json
import os
import boto3
from deltalake import DeltaTable, write_deltalake
from deltalake.exceptions import TableNotFoundError

def options():
    return {"AWS_ACCESS_KEY_ID": os.environ["MINIO_ROOT_USER"],
            "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_ROOT_PASSWORD"],
            "AWS_ENDPOINT_URL": os.getenv("AWS_ENDPOINT_URL", "http://minio:9000"),
            "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true",
            "AWS_S3_ALLOW_UNSAFE_RENAME": "true"}

def delta(name):
    return DeltaTable("s3://lake/" + name, storage_options=options())

def read(name):
    return delta(name).to_pyarrow_table()

def write(name, table, mode="overwrite"):
    write_deltalake("s3://lake/" + name, table, mode=mode, storage_options=options())

def s3():
    return boto3.client("s3", endpoint_url=options()["AWS_ENDPOINT_URL"],
                        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
                        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"], region_name="us-east-1")

def artifact(key, value):
    s3().put_object(Bucket="artifacts", Key=key, Body=json.dumps(value, ensure_ascii=False).encode("utf-8"), ContentType="application/json")
