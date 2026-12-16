import json
import os
import random
import subprocess
import time
import urllib.request
from pathlib import Path


def command(*args, input=None):
    result = subprocess.run(args, input=input, text=True, encoding='utf-8', capture_output=True)
    assert result.returncode == 0, 'Command failed: ' + ' '.join(args[:4])
    return result.stdout


def sql(query):
    output = command('docker', 'compose', 'exec', '-T', 'postgres', 'psql', '-U', 'postgres', '-d', 'capstone', '-At', '-v', 'ON_ERROR_STOP=1', input=query)
    return output.strip()


def rows(query):
    return json.loads(sql("SELECT coalesce(json_agg(t),'[]'::json) FROM (" + query + ') t;'))


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def env():
    return dict(line.split('=', 1) for line in Path('.env').read_text(encoding='utf-8').splitlines() if line and not line.startswith('#') and '=' in line)


def select():
    accounts = rows('SELECT a.*, f.confirmed_total_vnd, f.gold_version FROM crm.accounts a JOIN serving.account_features f ON f.account_id=a.id ORDER BY a.id')
    chosen = os.environ.get('TEST_ACCOUNT')
    account = next(a for a in accounts if a['id'] == chosen) if chosen else random.Random(int(os.environ.get('TEST_SEED', '42'))).choice(accounts)
    amount = int(os.environ.get('TEST_AMOUNT', random.Random(int(os.environ.get('TEST_SEED', '42'))).randrange(50, 350) * 1_000_000))
    return account, amount


def count():
    return int(sql('SELECT count(*) FROM erp.credit_requests;'))


def wait():
    for _ in range(90):
        try:
            with urllib.request.urlopen('http://127.0.0.1:28101/health', timeout=3) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        time.sleep(1)
    raise AssertionError('Agent health timeout')


def metric(service, name, labels):
    code = 'import urllib.request; print(urllib.request.urlopen("http://localhost:8000/metrics").read().decode())'
    text = command('docker', 'compose', 'exec', '-T', service, 'python', '-c', code)
    return sum(float(line.split()[-1]) for line in text.splitlines() if line.startswith(name + '{') and all(f'{key}="{value}"' in line for key, value in labels.items()))


def trace(env, role, thread_id):
    import base64
    try:
        urllib.request.urlopen('http://127.0.0.1:28109/api/public/health', timeout=2).close()
    except Exception:
        print('[WARN] Langfuse chưa chạy (CP5)')
        return
    token = base64.b64encode((env['LANGFUSE_PUBLIC_KEY'] + ':' + env['LANGFUSE_SECRET_KEY']).encode()).decode()
    from urllib.parse import urlencode
    for _ in range(20):
        req = urllib.request.Request('http://127.0.0.1:28109/api/public/traces?' + urlencode({'sessionId': role + ':' + thread_id}), headers={'Authorization': 'Basic ' + token})
        with urllib.request.urlopen(req, timeout=10) as r:
            if json.load(r)['data']:
                return
        time.sleep(2)
    raise AssertionError('Missing Langfuse trace')
