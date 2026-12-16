"""Strict shared user JWT contract."""
import time
import jwt

ROLES = ('viewer', 'analyst', 'admin', 'research')

def issue_token(sub, role, secret, ttl_seconds=3600):
    if role not in ROLES or not isinstance(sub, str) or not sub.strip():
        raise ValueError('Invalid subject or role')
    now = int(time.time())
    return jwt.encode(dict(iss='vin-day28', sub=sub, role=role, iat=now,
                           exp=now + ttl_seconds), secret, algorithm='HS256')

def verify_token(token, secret):
    claims = jwt.decode(token, secret, algorithms=['HS256'], issuer='vin-day28',
                        options={'require': ['exp', 'sub', 'role']})
    if claims['role'] not in ROLES or not isinstance(claims['sub'], str) or not claims['sub'].strip():
        raise jwt.InvalidTokenError('Invalid subject or role')
    return claims
