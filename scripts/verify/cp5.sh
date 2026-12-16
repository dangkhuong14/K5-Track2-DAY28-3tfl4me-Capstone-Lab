#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "$0")/../lib.sh"
cd "$REPO_ROOT"
{
    python3 -u -X utf8 scripts/verify/cp5.py
    make test
} 2>&1 | redact | tee evidence/cp5-agent.txt
