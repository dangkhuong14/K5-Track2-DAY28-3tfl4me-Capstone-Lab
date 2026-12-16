#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
a=$(mktemp -d)
b=$(mktemp -d)
trap 'rm -rf "$a" "$b"' EXIT
python3 data/generator/generate.py --seed "$SEED" --out "$a"
python3 data/generator/generate.py --seed "$SEED" --out "$b"
cmp "$a/SHA256SUMS" "$b/SHA256SUMS"
(cd "$a" && sha256sum -c SHA256SUMS)
echo 'PASS: deterministic SHA256SUMS match'
