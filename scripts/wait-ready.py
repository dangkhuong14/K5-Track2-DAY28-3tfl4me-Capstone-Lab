"""Wait for active Compose services, including the CDC registration job."""
import json
import subprocess
import time
import urllib.request
from pathlib import Path


def compose(*args):
    return subprocess.check_output(
        ["docker", "compose", *args], text=True, encoding="utf-8"
    )


def main():
    config = json.loads(compose("config", "--format", "json"))
    expected = set(config["services"])
    deadline = time.monotonic() + 900
    pending = []
    while time.monotonic() < deadline:
        raw = compose("ps", "--all", "--format", "json").strip()
        rows = json.loads(raw) if raw.startswith("[") else [
            json.loads(line) for line in raw.splitlines() if line
        ]
        pending = [f"{name}: missing" for name in expected - {r["Service"] for r in rows}]
        for row in rows:
            name = row["Service"]
            if name not in expected:
                continue
            if name == "register-cdc":
                ready = row["State"] == "exited" and row.get("ExitCode") == 0
            else:
                ready = row["State"] == "running" and row.get("Health") == "healthy"
            if not ready:
                pending.append(f"{name}: {row['State']} health={row.get('Health')} exit={row.get('ExitCode')}")
        if "qdrant" in expected:
            key = config["services"]["qdrant"]["environment"]["QDRANT__SERVICE__API_KEY"]
            try:
                request = urllib.request.Request(
                    "http://127.0.0.1:28107/readyz", headers={"api-key": key}
                )
                with urllib.request.urlopen(request, timeout=5) as response:
                    if response.status != 200:
                        pending.append(f"qdrant /readyz: HTTP {response.status}")
            except Exception as exc:
                pending.append(f"qdrant /readyz: {type(exc).__name__}")
        if not pending:
            print("PASS: all active services ready", flush=True)
            return
        print("Waiting: " + "; ".join(pending), flush=True)
        time.sleep(5)
    print("FAIL: readiness timed out after 900 seconds: " + "; ".join(pending), flush=True)
    subprocess.run(["docker", "compose", "ps", "-a"], check=False)
    # Redact service logs before displaying diagnostics.
    logs = compose("logs", "--no-color", "--tail=50")
    subprocess.run(["python3", "-X", "utf8", "scripts/redact.py"],
                   input=logs, text=True, encoding="utf-8", check=False)
    raise SystemExit(1)


if __name__ == "__main__":
    main()
