#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 data/generator/generate.py --seed "$SEED"
{
    printf 'BEGIN;\nTRUNCATE erp.credit_requests, erp.orders, crm.accounts CASCADE;\n'
    for pair in 'crm.accounts accounts' 'erp.orders orders' 'erp.credit_requests credit_requests'; do
        read -r table file <<< "$pair"
        printf "\\copy %s FROM stdin WITH (FORMAT csv, HEADER true)\n" "$table"
        cat "data/seed/$file.csv"
        printf '\\.\n'
    done
    printf 'COMMIT;\n'
} | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d capstone
