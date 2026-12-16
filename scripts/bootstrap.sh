#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "$0")/lib.sh"
cd "$REPO_ROOT"
python3 -X utf8 scripts/bootstrap.py
