#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "$0")/lib.sh"
cd "$REPO_ROOT"
strict=0
case "${1:-}" in --strict) strict=1;; '') ;; *) log_fail 'Usage: preflight.sh [--strict]'; exit 1;; esac
failed=0
warn() { log_info "WARNING: $*"; if (( strict )); then failed=1; fi; }
for tool in docker python3 curl openssl; do
    if command -v "$tool" >/dev/null; then log_pass "$tool có sẵn"; else log_fail "Thiếu $tool"; failed=1; fi
done
if version=$(docker compose version --short 2>/dev/null); then
    if python3 -c 'import re,sys; v=re.match(r"v?([0-9]+)[.]([0-9]+)",sys.argv[1]); sys.exit(0 if v and tuple(map(int,v.groups())) >= (2,24) else 1)' "$version"; then
        log_pass "Docker Compose $version >= 2.24"
    else log_fail 'Docker Compose yêu cầu >= 2.24'; failed=1; fi
else log_fail 'Không đọc được Docker Compose version'; failed=1; fi
if memory=$(docker info --format '{{.MemTotal}}' 2>/dev/null); then
    if [[ "$memory" =~ ^[0-9]+$ ]] && (( memory >= 11 * 1024 * 1024 * 1024 )); then log_pass 'Docker Engine RAM >= 11 GiB';
    else warn 'Docker Engine RAM < 11 GiB; CP0 cho phép tiếp tục, cần tăng WSL lên 12 GiB.'; fi
else log_fail 'Docker Engine không truy cập được'; failed=1; fi
if python3 - <<'PY'
import pathlib, sys
p = pathlib.Path('.llm.env')
keys = {'LLM_API_KEY', 'OPENROUTER_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'GEMINI_API_KEY', 'DEEPSEEK_API_KEY'}
found = False
if p.exists():
    for line in p.read_text().splitlines():
        key, sep, value = line.strip().partition('=')
        if key in keys and sep and value.strip().strip(chr(34)+chr(39)): found = True
sys.exit(0 if found else 1)
PY
then log_pass '.llm.env có khóa LLM được hỗ trợ'; else warn '.llm.env thiếu hoặc chưa có khóa LLM được hỗ trợ.'; fi
exit "$failed"
