import os
from fastapi import Header
from day28_common.http import require_bearer

def authenticate(authorization: str | None = Header(default=None)):
    require_bearer(authorization, os.environ["PIPELINE_TOKEN"])
