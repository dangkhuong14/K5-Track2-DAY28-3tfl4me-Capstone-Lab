#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 -u -X utf8 scripts/verify/cp4.py
