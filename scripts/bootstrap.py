"""Idempotently register the pre-generated LiteLLM virtual keys."""
import json
from pathlib import Path
import subprocess
import urllib.error
import urllib.parse
import urllib.request


def config():
    return json.loads(subprocess.check_output(
        ['docker', 'compose', 'config', '--format', 'json'], encoding='utf-8'))


def host_env():
    """Read host-only bootstrap credentials without passing them to LiteLLM."""
    values = {}
    path = Path(__file__).resolve().parents[1] / '.env'
    for line in path.read_text(encoding='utf-8').splitlines():
        name, sep, value = line.strip().partition('=')
        if sep and not name.startswith('#'):
            values[name] = value.strip().strip(chr(34) + chr(39))
    return values


def request(path, key=None, data=None, base='http://127.0.0.1:28108'):
    headers = {'Content-Type': 'application/json'}
    if key:
        headers['Authorization'] = 'Bearer ' + key
    req = urllib.request.Request(base + path, headers=headers,
                                 data=None if data is None else json.dumps(data).encode('utf-8'))
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            return response.status, response.read().decode('utf-8')
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode('utf-8')


def main():
    env = host_env()
    master = env['LITELLM_MASTER_KEY']
    for variable, alias, budget, models in [
        ('VK_AGENT', 'agent-api', 1.0, ['llm', 'embed']),
        ('VK_RESEARCH', 'research-agent', 0.5, ['llm', 'embed']),
        ('VK_PIPELINE', 'pipeline', 0.1, ['embed']),
        ('VK_MCP_KNOWLEDGE', 'mcp-knowledge', 0.1, ['embed']),
    ]:
        key = env[variable]
        code, _ = request('/key/info?key=' + urllib.parse.quote(key, safe=''), master)
        if code == 200:
            endpoint = '/key/update'
        elif code in (400, 404):
            endpoint = '/key/generate'
        else:
            raise SystemExit(f'FAIL key info {alias}: HTTP {code}')
        code, _ = request(endpoint, master, {
            'key': key, 'key_alias': alias, 'max_budget': budget, 'models': models,
        })
        if code != 200:
            raise SystemExit(f'FAIL key upsert {alias}: HTTP {code}')
        print(f'PASS virtual key {alias}: budget={budget}, models={models}')


if __name__ == '__main__':
    main()
