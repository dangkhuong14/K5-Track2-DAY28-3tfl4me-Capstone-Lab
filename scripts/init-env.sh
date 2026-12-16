#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/lib.sh"
cd "$REPO_ROOT"
umask 077
python3 scripts/init_env.py
chmod 600 .env 2>/dev/null || true
# Prometheus runs as unprivileged UID 65534 (nobody) and reads these mounted credentials_file paths :ro.
chmod 755 .work .work/secrets 2>/dev/null || true
chmod 644 .work/secrets/qdrant_api_key .work/secrets/litellm_master_key 2>/dev/null || true
if [[ $(stat -c %a .env) != 600 ]]; then
    log_info 'NOTE: drvfs không áp dụng quyền 600; quyền truy cập phụ thuộc Windows.'
fi
log_pass 'Khởi tạo môi trường; giữ nguyên giá trị có sẵn.'
