#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/lib.sh"
cd "$REPO_ROOT"
model=models/paraphrase-multilingual-MiniLM-L12-v2
files=(config.json tokenizer.json tokenizer_config.json sentencepiece.bpe.model special_tokens_map.json model.safetensors modules.json sentence_bert_config.json 1_Pooling/config.json config_sentence_transformers.json unigram.json)
if [[ -f $model/.ok ]]; then
    complete=true
    for file in "${files[@]}"; do [[ -s $model/$file ]] || complete=false; done
    if $complete; then log_pass 'Mô hình đã tải đủ'; exit 0; fi
fi
mkdir -p "$model/1_Pooling"
curl -fsSL --retry 3 https://huggingface.co/api/models/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 -o "$model/repo.json"
python3 -X utf8 - "$model/repo.json" "${files[@]}" <<'PY'
import json, sys
from pathlib import Path
available = {item['rfilename'] for item in json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))['siblings']}
missing = set(sys.argv[2:]) - available
if missing:
    raise SystemExit(f'Missing model files in HuggingFace API: {sorted(missing)}')
PY
for file in "${files[@]}"; do
    if [[ ! -s $model/$file ]]; then
        curl -fsSL --retry 3 "https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/resolve/main/$file" -o "$model/$file.part"
        mv "$model/$file.part" "$model/$file"
    fi
done
touch "$model/.ok"
log_pass 'Đã tải mô hình embedding'
