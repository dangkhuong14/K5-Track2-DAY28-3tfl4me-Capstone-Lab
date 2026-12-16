#!/usr/bin/env bash
set -euo pipefail
url=http://connect:8083/connectors
for ((i=0; i<120; i++)); do
    if curl -fsS "$url" >/dev/null; then break; fi
    sleep 2
done
# Never print the returned configuration or error response.
curl -fsS -o /tmp/registration.json -X PUT -H 'Content-Type: application/json' \
    --data-binary @/connect-init/connector.json "$url/vin-day28-cdc/config"
for ((i=0; i<120; i++)); do
    status=$(curl -fsS "$url/vin-day28-cdc/status" || true)
    status=$(printf '%s' "$status" | tr -d '[:space:]')
    connector='"connector":\{[^}]*"state":"RUNNING"'
    task='"tasks":\[\{[^}]*"state":"RUNNING"'
    if [[ "$status" =~ $connector && "$status" =~ $task ]]; then
        echo 'PASS: connector and tasks RUNNING'
        exit 0
    fi
    sleep 2
done
echo 'FAIL: connector did not become RUNNING' >&2
exit 1
