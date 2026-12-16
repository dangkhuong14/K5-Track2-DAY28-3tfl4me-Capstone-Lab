#!/usr/bin/env bash
REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export REPO_ROOT
log_info() { printf '[%s] INFO %s\n' "$(date -u +%FT%TZ)" "$*"; }
log_pass() { printf '[%s] PASS %s\n' "$(date -u +%FT%TZ)" "$*"; }
log_fail() { printf '[%s] FAIL %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }
redact() { python3 "$REPO_ROOT/scripts/redact.py"; }
