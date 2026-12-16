"""Idempotently register the pre-generated LiteLLM virtual keys."""
import json
import base64
import time
from uuid import uuid4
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
        payload = {
            'key': key, 'key_alias': alias, 'max_budget': budget, 'models': models,
        }
        if variable == 'VK_AGENT':
            payload['object_permission'] = {'mcp_servers': ['mcp_data', 'mcp_knowledge', 'mcp_actions']}
        code, _ = request(endpoint, master, payload)
        if code != 200:
            raise SystemExit(f'FAIL key upsert {alias}: HTTP {code}')
        print(f'PASS virtual key {alias}: budget={budget}, models={models}')
    running = subprocess.check_output(['docker','compose','ps','--services','--status','running'], encoding='utf-8').splitlines()
    if 'pipeline' in running and 'airflow-webserver' in running:
        bootstrap_lakehouse(env)


def airflow(env, path, data=None, method=None):
    token = base64.b64encode(('admin:'+env['AIRFLOW_ADMIN_PASSWORD']).encode('utf-8')).decode('ascii')
    req = urllib.request.Request('http://127.0.0.1:28102/api/v1'+path,
        data=None if data is None else json.dumps(data).encode('utf-8'), method=method,
        headers={'Content-Type':'application/json','Authorization':'Basic '+token})
    with urllib.request.urlopen(req,timeout=30) as response:
        return json.load(response)


def trigger_dag(env, dag):
    deadline = time.monotonic()+180
    while True:
        try:
            airflow(env,'/dags/'+dag,{'is_paused':False},'PATCH')
            break
        except urllib.error.HTTPError as exc:
            if exc.code!=404 or time.monotonic()>deadline:
                raise RuntimeError('Airflow DAG unavailable: '+dag) from None
            time.sleep(3)
    run_id = 'cp3__'+str(uuid4())
    airflow(env,'/dags/'+dag+'/dagRuns',{'dag_run_id':run_id})
    return run_id


def wait_dag(env, dag, run_id, timeout=600):
    deadline = time.monotonic()+timeout
    while time.monotonic()<deadline:
        state=airflow(env,'/dags/'+dag+'/dagRuns/'+run_id)['state']
        if state=='success':
            return
        if state=='failed':
            raise RuntimeError('DAG failed: '+dag)
        time.sleep(3)
    raise TimeoutError('DAG timeout: '+dag)


def bootstrap_lakehouse(env):
    code,_=request('/publication',env['PIPELINE_TOKEN'],base='http://127.0.0.1:28116')
    req=urllib.request.Request('http://127.0.0.1:28107/collections/docs',headers={'api-key':env['QDRANT_API_KEY']})
    try:
        with urllib.request.urlopen(req,timeout=20) as response:
            count=json.load(response)['result']['points_count']
    except urllib.error.HTTPError as exc:
        if exc.code!=404:
            raise
        count=0
    if code==404 or count<40:
        runs=[(dag,trigger_dag(env,dag)) for dag in ('cdc_pipeline','docs_pipeline')]
        for dag,run_id in runs:
            wait_dag(env,dag,run_id)
        code,_=request('/publication',env['PIPELINE_TOKEN'],base='http://127.0.0.1:28116')
        if code!=200:
            raise RuntimeError('Bootstrap finished without Gold publication')
        with urllib.request.urlopen(req,timeout=20) as response:
            if json.load(response)['result']['points_count']<40:
                raise RuntimeError('Bootstrap finished without 40 documents')
        print('PASS lakehouse bootstrap: both DAG runs succeeded')


if __name__ == '__main__':
    main()
