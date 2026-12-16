#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
a=$(mktemp -d)
b=$(mktemp -d)
trap 'rm -rf "$a" "$b"' EXIT
SEED="${SEED:-42}"
python3 data/generator/generate.py --seed "$SEED" --out "$a"
python3 data/generator/generate.py --seed "$SEED" --out "$b"
cmp "$a/SHA256SUMS" "$b/SHA256SUMS"
if [ "$SEED" = "42" ] && [ -f data/seed/SHA256SUMS ]; then
    cmp "$a/SHA256SUMS" data/seed/SHA256SUMS
fi
(cd "$a" && sha256sum -c SHA256SUMS)
echo 'PASS: deterministic SHA256SUMS match'
