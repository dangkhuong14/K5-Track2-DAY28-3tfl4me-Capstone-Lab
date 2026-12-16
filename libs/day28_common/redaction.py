import os

def redact(value):
    result = str(value)
    for name, secret in os.environ.items():
        if secret and any(word in name for word in ("PASSWORD", "TOKEN", "KEY")):
            result = result.replace(secret, "[REDACTED]")
    return result
