"""CP1 integration verification. Never print credentials or API response bodies."""
import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time
import tempfile
from unittest.mock import patch
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bootstrap import config, host_env, request


def check(ok, label):
    if not ok:
        raise SystemExit('FAIL ' + label)
    print('PASS ' + label, flush=True)


def renderer_self_test():
    root = Path(__file__).resolve().parents[2]
    render = runpy.run_path(str(root / 'scripts/render-litellm-config.py'))['render']
    cases = [
        ('LLM_API_KEY', 'openai/gpt-4o-mini', 'openai/gpt-4o-mini', True),
        ('OPENROUTER_API_KEY', 'openai/gpt-4o-mini', 'openrouter/openai/gpt-4o-mini', True),
        ('MISTRAL_API_KEY', 'mistral/mistral-small-latest', 'mistral/mistral-small-latest', False),
    ]
    (root / '.work').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root / '.work') as directory:
        output = Path(directory) / 'config.yaml'
        for key, model, expected, explicit_key in cases:
            with patch.dict(os.environ, {key: 'self-test-secret', 'LLM_MODEL': model,
                                        'LITELLM_DB_PASSWORD': 'self-test-db-secret'}, clear=True):
                render(root / 'infra/litellm/config.template.yaml', output)
                text = output.read_text(encoding='utf-8')
                params = json.loads(text)['model_list'][0]['litellm_params']
                check(os.environ['DAY28_LLM_MODEL'] == expected and ('api_key' in params) == explicit_key
                      and 'self-test-secret' not in text and 'self-test-db-secret' not in text,
                      'renderer ' + key + ': routing and no literal secrets')
        with patch.dict(os.environ, {'QDRANT_API_KEY': 'self-test-qdrant', 'LLM_MODEL': 'mistral/test'}, clear=True):
            try:
                render(root / 'infra/litellm/config.template.yaml', output)
            except ValueError as exc:
                check(str(exc).startswith('Thiếu khóa API LLM'), 'renderer rejects missing LLM key (Qdrant excluded)')
            else:
                check(False, 'renderer rejects missing LLM key')


def spend_timestamp(value):
    if not value:
        return datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
    timestamp = datetime.datetime.fromisoformat(str(value).replace(' ', 'T').replace('Z', '+00:00'))
    return timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=datetime.timezone.utc)


def dc(*args):
    return subprocess.check_output(['docker', 'compose', *args], encoding='utf-8')


def sql(statement, role='postgres'):
    return subprocess.run(['docker', 'compose', 'exec', '-T', 'postgres', 'psql',
                           '-v', 'ON_ERROR_STOP=1', '-U', role, '-d', 'capstone', '-At'],
                          input=statement, text=True, encoding='utf-8', capture_output=True)


def buckets(env):
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    day = stamp[:8]
    empty = hashlib.sha256(b'').hexdigest()
    host = '127.0.0.1:28103'
    signed = 'host;x-amz-content-sha256;x-amz-date'
    canonical = f'GET\n/\n\nhost:{host}\nx-amz-content-sha256:{empty}\nx-amz-date:{stamp}\n\n{signed}\n{empty}'
    scope = day + '/us-east-1/s3/aws4_request'
    to_sign = f'AWS4-HMAC-SHA256\n{stamp}\n{scope}\n' + hashlib.sha256(canonical.encode()).hexdigest()
    key = ('AWS4' + env['MINIO_ROOT_PASSWORD']).encode()
    for part in [day, 'us-east-1', 's3', 'aws4_request']:
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    auth = f"AWS4-HMAC-SHA256 Credential={env['MINIO_ROOT_USER']}/{scope}, SignedHeaders={signed}, Signature={signature}"
    req = urllib.request.Request('http://' + host + '/', headers={
        'Authorization': auth, 'x-amz-date': stamp, 'x-amz-content-sha256': empty})
    with urllib.request.urlopen(req, timeout=10) as response:
        body = response.read().decode('utf-8')
    for name in ['lake', 'artifacts', 'langfuse']:
        check(f'<Name>{name}</Name>' in body, 'MinIO bucket ' + name)


def main():
    renderer_self_test()
    cfg = config()['services']
    env = host_env()
    check('accepting connections' in dc('exec', '-T', 'postgres', 'pg_isready', '-U', 'postgres', '-d', 'capstone'), 'Postgres ready')
    check('vector' in sql(r'\dx').stdout, 'Postgres vector extension')
    check(sql('SHOW wal_level;').stdout.strip() == 'logical', 'WAL logical')
    tables = sql("SELECT schemaname||'.'||tablename FROM pg_publication_tables WHERE pubname='day28_publication';").stdout.splitlines()
    check(set(tables) == {'crm.accounts', 'erp.orders', 'erp.credit_requests'}, 'publication has all three tables')
    for table, update in [('crm.accounts', 'credit_vnd=0'), ('erp.credit_requests', "reason='denied'")]:
        for statement in [f'UPDATE {table} SET {update};', f'DELETE FROM {table};']:
            result = sql(statement, 'agent_app')
            check(result.returncode != 0 and 'permission denied' in result.stderr, 'agent_app denied ' + statement.split()[0] + ' ' + table)
    result = sql("INSERT INTO crm.accounts VALUES ('CP1-DENIED','test','test','sme','active',0,now());", 'agent_app')
    check(result.returncode != 0 and 'permission denied' in result.stderr, 'agent_app denied INSERT crm.accounts')
    buckets(cfg['minio']['environment'])
    for headers, expected in [({}, 401), ({'api-key': cfg['qdrant']['environment']['QDRANT__SERVICE__API_KEY']}, 200)]:
        req = urllib.request.Request('http://127.0.0.1:28107/collections', headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                code = response.status
        except urllib.error.HTTPError as exc:
            code = exc.code
        check(code == expected, f'Qdrant HTTP {expected}')
    check(request('/health/liveliness')[0] == 200, 'LiteLLM liveliness')
    check(request('/v1/models', 'sk-invalid-cp1')[0] == 401, 'LiteLLM invalid bearer rejected')
    started = datetime.datetime.now(datetime.timezone.utc)
    code, body = request('/v1/chat/completions', env['VK_AGENT'], {
        'model': 'llm', 'messages': [{'role': 'user', 'content': 'Hãy chào người dùng bằng tiếng Việt trong một câu ngắn.'}], 'max_tokens': 80,
    })
    check(code == 200, 'chat HTTP 200')
    chat = json.loads(body)
    answer = chat['choices'][0]['message']['content']
    check(bool(answer and any(ord(c) > 127 for c in answer)), 'valid Vietnamese answer')
    print('Vietnamese answer: ' + answer, flush=True)
    code, body = request('/v1/embeddings', env['VK_PIPELINE'], {'model': 'embed', 'input': ['Chính sách tín dụng Việt Nam']})
    check(code == 200, 'embedding HTTP 200')
    embedding = json.loads(body)
    check(len(embedding['data'][0]['embedding']) == 384, 'embedding dimensions 384')
    deadline = time.monotonic() + 75
    found = []
    while time.monotonic() < deadline:
        code, body = request('/spend/logs', env['LITELLM_MASTER_KEY'])
        if code == 200:
            rows = json.loads(body)
            if isinstance(rows, dict):
                rows = rows.get('data', rows.get('logs', []))
            found = [r for r in rows if r.get('request_id') == chat.get('id') or spend_timestamp(r.get('startTime')) >= started]
            types = {str(r.get('call_type', '')).removeprefix('a') for r in found}
            if 'completion' in types and 'embedding' in types:
                break
        time.sleep(5)
    check(any(r.get('call_type') in ('completion', 'acompletion') for r in found), 'spend log contains chat call')
    check(any(r.get('call_type') in ('embedding', 'aembedding') for r in found), 'spend log contains embedding call')
    check(any(float(r.get('spend') or 0) > 0 for r in found), 'chat spend recorded')
    code, body = request('/metrics/', env['LITELLM_MASTER_KEY'])
    check(code == 200 and 'litellm_' in body, 'metrics HTTP 200 with litellm_ series')
    before = dc('ps', '-q').splitlines()
    for _ in range(2):
        subprocess.run(['make', 'up', 'PROFILES=core,agents'], check=True)
        check(dc('ps', '-q').splitlines() == before, 'make up recreates zero containers')
    print('PASS CP1 complete', flush=True)


if __name__ == '__main__':
    main()
