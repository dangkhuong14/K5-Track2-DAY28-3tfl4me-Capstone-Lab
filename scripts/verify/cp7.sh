#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/../lib.sh"
cd "$REPO_ROOT"
mkdir -p evidence
python3 -u -X utf8 scripts/verify/cp7.py 2>&1 | redact | tee evidence/cp7-integration.txt
