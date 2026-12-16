#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "$0")/../lib.sh"
cd "$REPO_ROOT"
mkdir -p evidence
verify() {
    log_info 'CP0: Docker Engine và Compose'
    docker info --format 'Memory={{.MemTotal}} CPUs={{.NCPU}} Runtimes={{range $k,$v := .Runtimes}}{{$k}} {{end}}' | sed 's/[[:space:]]*$//' || return 1
    docker compose version || return 1
    git check-ignore -v .env .llm.env || return 1
    for file in .env .llm.env; do git check-ignore -q "$file" || return 1; done
    if git check-ignore -q .env.example; then log_fail '.env.example bị ignore'; return 1; fi
    log_pass '.env và .llm.env ignored; .env.example không ignored'
    bash scripts/init-env.sh || return 1
    first=$(sha256sum .env)
    bash scripts/init-env.sh || return 1
    second=$(sha256sum .env)
    [[ "$first" == "$second" ]] || { log_fail 'init-env không idempotent'; return 1; }
    [[ -s .work/secrets/qdrant_api_key ]] || return 1
    log_pass 'Hai lần init-env có cùng SHA256; qdrant credentials_file tồn tại'
    bash scripts/preflight.sh || return 1
    log_pass 'CP0 hoàn tất'
}
verify 2>&1 | redact | tee evidence/cp0-setup.txt
