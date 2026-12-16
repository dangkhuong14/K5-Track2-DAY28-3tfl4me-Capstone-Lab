#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "$0")/../lib.sh"
cd "$REPO_ROOT"
export COMPOSE_PROFILES=core,agents
mkdir -p evidence
python3 -X utf8 scripts/verify/cp1.py 2>&1 | redact | tee evidence/cp1-core.txt
