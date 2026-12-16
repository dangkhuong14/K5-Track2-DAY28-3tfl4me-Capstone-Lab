import hmac
from fastapi import HTTPException

def require_bearer(value, token):
    if not token or not hmac.compare_digest((value or "").encode(), ("Bearer " + token).encode()):
        raise HTTPException(401, "Invalid bearer token")
