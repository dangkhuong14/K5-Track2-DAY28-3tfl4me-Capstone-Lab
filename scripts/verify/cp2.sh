#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export COMPOSE_PROFILES=core,data
python3 -X utf8 scripts/verify/cp2.py
