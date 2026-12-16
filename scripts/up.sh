#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/lib.sh"
cd "$REPO_ROOT"
export COMPOSE_PROFILES="${PROFILES:-core,data,agents,observability}"
bash scripts/init-env.sh
if [[ -f scripts/models.sh && ",$COMPOSE_PROFILES," =~ ,(data|agents|observability), ]]; then
    bash scripts/models.sh
fi
if [[ ",$COMPOSE_PROFILES," =~ ,(agents|observability), ]]; then
    docker image inspect python:3.12-alpine >/dev/null 2>&1 || docker pull python:3.12-alpine
fi
docker compose up -d --build
python3 -X utf8 scripts/wait-ready.py
if [[ -f scripts/bootstrap.sh ]] && docker compose ps --services --status running | python3 -c 'import sys; sys.exit("litellm" not in sys.stdin.read().splitlines())'; then
    bash scripts/bootstrap.sh
fi
