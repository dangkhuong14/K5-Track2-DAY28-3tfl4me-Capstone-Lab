import hashlib

def request_id(key):
    return f'R-{int(hashlib.sha256(key.encode()).hexdigest()[:12], 16) % 10**10:010d}'

def validate_credit(amount, reason, key):
    if not 0 < amount <= 5_000_000_000:
        raise ValueError('requested_vnd must be > 0 and <= 5000000000')
    if not 8 <= len(key) <= 80 or not reason.strip():
        raise ValueError('idempotency_key must have 8..80 characters; reason is required')
