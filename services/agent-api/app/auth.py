import hmac
import os
import jwt
from fastapi import Header, HTTPException
from day28_common.auth import issue_token, verify_token


def authenticate(authorization: str = Header(default='')):
    try:
        if not authorization.startswith('Bearer '):
            raise jwt.InvalidTokenError()
        token = authorization[7:]
        return verify_token(token, os.environ['JWT_SECRET']), token
    except jwt.InvalidTokenError:
        raise HTTPException(401, 'Unauthorized') from None


def login(username, password):
    expected = os.environ.get({'analyst': 'ANALYST_PASSWORD', 'viewer': 'VIEWER_PASSWORD'}.get(username, ''), '')
    if not expected or not hmac.compare_digest(password.encode(), expected.encode()):
        raise HTTPException(401, 'Unauthorized')
    return {'access_token': issue_token(username, username, os.environ['JWT_SECRET']),
            'token_type': 'bearer', 'role': username}
