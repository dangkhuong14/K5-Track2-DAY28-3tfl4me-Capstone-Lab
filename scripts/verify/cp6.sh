#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "$0")/../lib.sh"
cd "$REPO_ROOT"
mkdir -p evidence
python3 -u -X utf8 scripts/verify/cp6.py 2>&1 | redact | tee evidence/cp6-observability.txt
