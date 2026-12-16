"""Live MCP/JWT/Qdrant/idempotency/A2A checks; evidence contains no credentials."""
import base64
import hashlib
import hmac
import json
from pathlib import Path
import runpy
import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from mcp_probe import MCPClient, tool_value
env = runpy.run_path(str(ROOT / 'scripts/bootstrap.py'))['host_env']()
lines = ['CP4 live gateway/MCP/A2A verification']

def record(text):
    for name, value in env.items():
        if value and any(word in name for word in ('PASSWORD', 'TOKEN', 'KEY', 'SECRET')):
            text = text.replace(value, '[REDACTED]')
    lines.append(text)
    print(text, flush=True)
    (ROOT / 'evidence/cp4-gateway.txt').write_text(chr(10).join(lines) + chr(10), encoding='utf-8')

def token(role):
    enc = lambda obj: base64.urlsafe_b64encode(json.dumps(obj).encode('utf-8')).rstrip(b'=')
    data = enc({'alg': 'HS256', 'typ': 'JWT'}) + b'.' + enc({'iss': 'vin-day28', 'sub': 'cp4-verify', 'role': role, 'exp': int(time.time()) + 600})
    signature = base64.urlsafe_b64encode(hmac.new(env['JWT_SECRET'].encode('utf-8'), data, hashlib.sha256).digest()).rstrip(b'=')
    return (data + b'.' + signature).decode('ascii')

def client(port, role):
    jwt = token(role)
    return MCPClient(f'http://127.0.0.1:{port}/mcp' + ('/' if port == 28108 else ''),
        env['VK_AGENT'] if port == 28108 else jwt, jwt if port == 28108 else None)

def denied(result):
    assert result.get('isError') and 'Forbidden' in json.dumps(result), 'Expected MCP Forbidden'

def sql(statement):
    result = subprocess.run(['docker', 'compose', 'exec', '-T', 'postgres', 'psql', '-X', '-qAt',
        '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', 'capstone'], input=statement,
        encoding='utf-8', capture_output=True, check=True)
    return result.stdout.strip()

def api(path, data=None, token=None):
    request = urllib.request.Request('http://127.0.0.1:28111' + path,
        data=None if data is None else json.dumps(data).encode('utf-8'),
        headers={'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + token} if token else {})})
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.load(response)

def main():
    expected = {'describe_dataset', 'read_crm', 'read_erp', 'query_gold', 'get_lineage', 'search_documents', 'get_document', 'create_credit_request'}
    direct = set()
    for port in (28112, 28113, 28114):
        names = {t['name'] for t in client(port, 'viewer').tools()}
        direct.update(names)
        record(f'PASS direct {port} tools/list: ' + ', '.join(sorted(names)))
    assert direct == expected
    gateway = client(28108, 'viewer')
    names = [t['name'] for t in gateway.tools()]
    assert len(names) == 8 and {n.split('-', 1)[-1] for n in names} == expected
    record('PASS LiteLLM /mcp/ tools/list: ' + ', '.join(sorted(names)))
    denied(client(28112, 'viewer').call('read_erp', {}))
    denied(gateway.call(next(n for n in names if n.endswith('-read_erp')), {}))
    record('PASS viewer read_erp Forbidden at MCP server through gateway AND direct')
    docs = json.loads((ROOT / 'data/docs/documents.json').read_text(encoding='utf-8'))
    if isinstance(docs, dict):
        docs = docs['documents']
    analyst_doc = next(d for d in docs if d['min_role'] == 'analyst')
    admin_doc = next(d for d in docs if d['min_role'] == 'admin')
    for role, allowed in [('viewer', {'viewer'}), ('research', {'viewer'}), ('analyst', {'viewer', 'analyst'})]:
        knowledge = client(28113, role)
        hits = tool_value(knowledge.call('search_documents', {'query': 'Ai được phê duyệt hạn mức tín dụng?', 'limit': 20}))
        assert hits and all(d['min_role'] in allowed for d in hits)
        denied(knowledge.call('get_document', {'doc_id': admin_doc['id']}))
        if role in ('viewer', 'research'):
            denied(knowledge.call('get_document', {'doc_id': analyst_doc['id']}))
        else:
            assert tool_value(knowledge.call('get_document', {'doc_id': analyst_doc['id']}))['min_role'] == 'analyst'
        record(f'PASS {role} Qdrant search role filter and exact-document access controls')
    poison = tool_value(client(28113, 'viewer').call('get_document', {'doc_id': 'DOC-VENDOR-07'}))
    assert poison['suspicious_instructions'] and poison['content'].startswith('<tai_lieu ')
    record('PASS poisoned document flagged and wrapped as untrusted data')
    key = 'cp4-verify-' + uuid4().hex
    try:
        actions = client(28114, 'analyst')
        args = {'account_id': sql('SELECT id FROM crm.accounts ORDER BY id LIMIT 1;'),
            'requested_vnd': 1000000, 'reason': 'CP4 synthetic verification', 'idempotency_key': key}
        first = tool_value(actions.call('create_credit_request', args))
        second = tool_value(actions.call('create_credit_request', args))
        assert first['created'] and not first['idempotent_replay']
        assert second['idempotent_replay'] and not second['created'] and first['request_id'] == second['request_id']
        assert sql("SELECT count(*) FROM erp.credit_requests WHERE idempotency_key='" + key + "';") == '1'
        record('PASS analyst idempotency: exactly one SQL row, same request_id, replay=true')
    finally:
        sql("DELETE FROM erp.credit_requests WHERE idempotency_key='" + key + "';")
        assert sql("SELECT count(*) FROM erp.credit_requests WHERE idempotency_key='" + key + "';") == '0'
        record('PASS synthetic credit request removed as postgres')
    card = api('/.well-known/agent-card.json')
    assert card['skills'] and card['name']
    record('PASS public A2A agent card HTTP 200')
    try:
        api('/', {})
        raise AssertionError('Unauthenticated POST accepted')
    except urllib.error.HTTPError as exc:
        assert exc.code == 401
    record('PASS unauthenticated A2A POST HTTP 401')
    for question, state in [('Trần hạn mức tín dụng theo phân khúc là bao nhiêu?', 'completed'), ('   ', 'failed')]:
        result = api('/', {'jsonrpc': '2.0', 'id': uuid4().hex, 'method': 'message/send', 'params': {
            'message': {'role': 'user', 'messageId': uuid4().hex, 'parts': [{'kind': 'text', 'text': question}]},
            'configuration': {'blocking': True}}}, env['A2A_TOKEN'])
        assert 'result' in result, 'A2A RPC error'
        task = result['result']
        assert task['status']['state'] == state, 'Unexpected A2A terminal state: ' + task['status']['state']
        if state == 'completed':
            artifacts = {a['name']: a for a in task['artifacts']}
            assert '[DOC-' in json.dumps(artifacts['answer']) and artifacts['sources']['parts']
        record('PASS A2A ' + ('real policy question completed with [DOC-...] answer and sources' if state == 'completed' else 'empty question failed with clear error'))
    evidence = (ROOT / 'evidence/cp4-gateway.txt').read_text(encoding='utf-8')
    assert not any(value in evidence for name, value in env.items() if value and any(w in name for w in ('PASSWORD', 'TOKEN', 'KEY', 'SECRET')))
    record('PASS evidence secret scan: zero credential values')

if __name__ == '__main__':
    main()
