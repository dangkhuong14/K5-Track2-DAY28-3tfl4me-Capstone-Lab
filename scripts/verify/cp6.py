import base64
import json
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode


def ts():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def log(level, msg):
    print(f'[{ts()}] [{level}] {msg}', flush=True)


def load_env():
    return dict(
        line.split('=', 1)
        for line in Path('.env').read_text(encoding='utf-8').splitlines()
        if line and not line.startswith('#') and '=' in line
    )


def run(*args):
    res = subprocess.run(args, text=True, encoding='utf-8', capture_output=True)
    if res.returncode != 0:
        raise AssertionError(f"Command failed ({res.returncode}): {' '.join(args)}\n{res.stderr}")
    return res.stdout


def http_json(url, method='GET', headers=None, body=None, timeout=60):
    data = json.dumps(body).encode('utf-8') if body is not None else None
    hdrs = dict(headers or {})
    if data is not None:
        hdrs.setdefault('Content-Type', 'application/json')
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def parse_mib(token):
    m = re.match(r'^([0-9.]+)\s*([KMG]i?B|B)$', token.strip())
    if not m:
        return 0.0
    val, unit = float(m.group(1)), m.group(2)
    scale = {
        'B': 1 / (1024 * 1024),
        'KiB': 1 / 1024, 'KB': 1 / 1024,
        'MiB': 1.0, 'MB': 1.0,
        'GiB': 1024.0, 'GB': 1024.0,
    }
    return val * scale.get(unit, 0.0)


def check_containers_and_ram():
    raw = run('docker', 'compose', 'ps', '--all', '--format', 'json').strip()
    rows = json.loads(raw) if raw.startswith('[') else [json.loads(l) for l in raw.splitlines() if l]
    healthy = [r['Service'] for r in rows if r['State'] == 'running' and r.get('Health') == 'healthy']
    exited_ok = [r['Service'] for r in rows if r['Service'] == 'register-cdc' and r['State'] == 'exited' and r.get('ExitCode') == 0]
    if len(healthy) != 22 or len(exited_ok) != 1:
        raise AssertionError(f'Expected 22 healthy + register-cdc exited 0, got healthy={len(healthy)}, register-cdc={exited_ok}')
    log('PASS', f'Stack containers: {len(healthy)}/22 healthy + register-cdc exited 0')

    names = [r['Name'] for r in rows if r['State'] == 'running']
    stats = run('docker', 'stats', '--no-stream', '--format', '{{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}', *names)
    total_mib = 0.0
    for line in stats.splitlines():
        if not line.strip():
            continue
        name, mem, cpu = line.split('\t')
        used = mem.split('/')[0].strip()
        total_mib += parse_mib(used)
        log('INFO', f'  stats {name}: {mem} ({cpu})')
    total_gib = total_mib / 1024.0
    if total_gib >= 12.0:
        raise AssertionError(f'Total RAM {total_gib:.2f} GiB >= 12 GiB limit')
    log('PASS', f'Total stack RAM: {total_gib:.2f} GiB (< 12 GiB)')


def check_prometheus():
    out = run('docker', 'compose', 'exec', '-T', 'prometheus', 'promtool', 'check', 'rules', '/etc/prometheus/slo.yaml')
    if 'SUCCESS' not in out:
        raise AssertionError(f'promtool failed: {out}')
    log('PASS', f'promtool check rules: {out.strip().splitlines()[-1].strip()}')

    targets = []
    up = []
    for _ in range(15):
        targets = http_json('http://127.0.0.1:28106/api/v1/targets')['data']['activeTargets']
        up = [t['labels']['job'] for t in targets if t['health'] == 'up']
        if len(targets) == 10 and len(up) == 10:
            break
        time.sleep(3)
    if len(targets) != 10 or len(up) != 10:
        raise AssertionError(f'Prometheus targets {len(up)}/{len(targets)} up: {up}')
    log('PASS', f'Prometheus targets: 10/10 UP ({", ".join(sorted(up))})')

    groups = http_json('http://127.0.0.1:28106/api/v1/rules')['data']['groups']
    rule_names = {r['name'] for g in groups for r in g['rules']}
    required = {
        'day28:agent_availability:ratio_1h',
        'day28:agent_latency_p95:5m',
        'AgentAvailabilityLow',
        'AgentLatencyHigh',
        'PipelineStalled',
        'PipelineErrors',
        'ScrapeDown',
    }
    missing = required - rule_names
    if missing:
        raise AssertionError(f'Missing Prometheus rules: {sorted(missing)}')
    log('PASS', f'Prometheus SLO & alert rules loaded ({len(required)}/{len(required)})')


def check_alert_drill():
    log('INFO', 'Alert drill: stopping pipeline to trigger ScrapeDown...')
    run('docker', 'compose', 'stop', 'pipeline')
    try:
        fired = False
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            alerts = http_json('http://127.0.0.1:28106/api/v1/alerts')['data']['alerts']
            matching = [
                a for a in alerts
                if a['labels'].get('alertname') == 'ScrapeDown'
                and a['labels'].get('job') == 'pipeline'
                and a['state'] == 'firing'
            ]
            if matching:
                fired = True
                log('PASS', f'Alert ScrapeDown fired for job=pipeline (state={matching[0]["state"]})')
                break
            time.sleep(5)
        if not fired:
            raise AssertionError('ScrapeDown alert did not fire within 180s after stopping pipeline')
    finally:
        log('INFO', 'Alert drill: restarting pipeline...')
        run('docker', 'compose', 'start', 'pipeline')

    deadline = time.monotonic() + 180
    resolved = False
    while time.monotonic() < deadline:
        try:
            health = http_json('http://127.0.0.1:28116/health', timeout=5)
            if health.get('status') != 'ok':
                time.sleep(3)
                continue
        except Exception:
            time.sleep(3)
            continue
        alerts = http_json('http://127.0.0.1:28106/api/v1/alerts')['data']['alerts']
        active = [
            a for a in alerts
            if a['labels'].get('alertname') == 'ScrapeDown'
            and a['labels'].get('job') == 'pipeline'
        ]
        if not active:
            resolved = True
            log('PASS', 'Alert ScrapeDown resolved and pipeline is healthy again')
            break
        time.sleep(5)
    if not resolved:
        raise AssertionError('ScrapeDown alert did not resolve within 180s after restarting pipeline')


def check_grafana(env):
    auth = 'Basic ' + base64.b64encode(('admin:' + env['GRAFANA_ADMIN_PASSWORD']).encode()).decode()
    dash = http_json(
        'http://127.0.0.1:28105/api/dashboards/uid/day28-overview',
        headers={'Authorization': auth},
    )['dashboard']
    panels = dash['panels']
    if len(panels) < 16:
        raise AssertionError(f'Expected >= 16 Grafana panels, got {len(panels)}')
    non_empty = 0
    for p in panels:
        queries = [
            {
                'refId': t['refId'],
                'datasource': {'type': 'prometheus', 'uid': 'prometheus'},
                'expr': t['expr'],
                'instant': True,
            }
            for t in p['targets']
        ]
        res = http_json(
            'http://127.0.0.1:28105/api/ds/query',
            method='POST',
            headers={'Authorization': auth},
            body={'from': 'now-1h', 'to': 'now', 'queries': queries},
        )['results']
        frames = sum(len(v.get('frames', [])) for v in res.values())
        if frames > 0:
            non_empty += 1
    if non_empty < len(panels):
        raise AssertionError(f'Only {non_empty}/{len(panels)} Grafana panels returned data')
    log('PASS', f'Grafana dashboard day28-overview: {len(panels)} panels, {non_empty}/{len(panels)} non-empty via /api/ds/query')


def check_langfuse_fail_open(env):
    login = http_json(
        'http://127.0.0.1:28101/auth/login',
        method='POST',
        body={'username': 'analyst', 'password': env['ANALYST_PASSWORD']},
    )
    jwt_token = login['access_token']
    log('INFO', 'Fail-open drill: stopping langfuse-web...')
    run('docker', 'compose', 'stop', 'langfuse-web')
    try:
        started = time.monotonic()
        chat = http_json(
            'http://127.0.0.1:28101/chat',
            method='POST',
            headers={'Authorization': 'Bearer ' + jwt_token},
            body={'message': 'Trả lời ngắn gọn: 1 + 1 bằng mấy? Không cần gọi công cụ.'},
            timeout=60,
        )
        elapsed = time.monotonic() - started
        if chat.get('status') != 'done' or not chat.get('answer'):
            raise AssertionError(f'Fail-open /chat failed while langfuse-web down: {chat}')
        log('PASS', f'Langfuse fail-open verified: /chat returned done in {elapsed:.2f}s while langfuse-web was stopped')
    finally:
        log('INFO', 'Fail-open drill: restarting langfuse-web...')
        run('docker', 'compose', 'start', 'langfuse-web')

    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen('http://127.0.0.1:28109/api/public/health', timeout=5) as r:
                if r.status == 200:
                    log('PASS', 'langfuse-web healthy again after fail-open drill')
                    return
        except Exception:
            pass
        time.sleep(3)
    raise AssertionError('langfuse-web did not become healthy within 180s after restart')


def check_langfuse(env):
    login = http_json(
        'http://127.0.0.1:28101/auth/login',
        method='POST',
        body={'username': 'analyst', 'password': env['ANALYST_PASSWORD']},
    )
    jwt_token = login['access_token']
    chat = http_json(
        'http://127.0.0.1:28101/chat',
        method='POST',
        headers={'Authorization': 'Bearer ' + jwt_token},
        body={'message': 'Tra cứu thông tin khách hàng C-0001 từ CRM (chỉ đọc, không tạo yêu cầu).'},
        timeout=120,
    )
    thread_id = chat['thread_id']
    session_id = f'analyst:{thread_id}'
    log('INFO', f'Sent analyst /chat (session={session_id}, tools={chat.get("tool_calls")})')
    if 'read_crm' not in chat.get('tool_calls', []):
        raise AssertionError(f'Expected read_crm in tool_calls, got {chat.get("tool_calls")}')

    lf_auth = 'Basic ' + base64.b64encode((env['LANGFUSE_PUBLIC_KEY'] + ':' + env['LANGFUSE_SECRET_KEY']).encode()).decode()
    trace = None
    for _ in range(30):
        traces = http_json(
            'http://127.0.0.1:28109/api/public/traces?' + urlencode({'sessionId': session_id}),
            headers={'Authorization': lf_auth},
        ).get('data', [])
        matching = [t for t in traces if t.get('name') == 'agent-chat']
        if matching:
            trace = matching[0]
            break
        time.sleep(2)
    if not trace:
        raise AssertionError(f'Missing Langfuse agent-chat trace for sessionId={session_id}')
    trace_id = trace['id']
    log('PASS', f'Langfuse trace agent-chat found: trace_id={trace_id} sessionId={session_id}')

    obs_names = []
    has_tool = False
    has_llm = False
    for _ in range(20):
        obs = http_json(
            'http://127.0.0.1:28109/api/public/observations?' + urlencode({'traceId': trace_id}),
            headers={'Authorization': lf_auth},
        ).get('data', [])
        obs_names = [(o.get('type'), o.get('name')) for o in obs]
        has_tool = any(o.get('name') == 'read_crm' for o in obs)
        has_llm = any(o.get('type') == 'GENERATION' or 'litellm' in (o.get('name') or '').lower() for o in obs)
        if has_tool and has_llm:
            break
        time.sleep(2)
    log('INFO', f'Langfuse observations on {trace_id}: {obs_names}')
    if not has_tool:
        raise AssertionError(f'Missing tool span (read_crm) in Langfuse observations: {obs_names}')
    if not has_llm:
        raise AssertionError(f'Missing nested LiteLLM generation in same trace {trace_id}: {obs_names}')
    log('PASS', f'Langfuse trace {trace_id} contains both tool span (read_crm) AND nested LiteLLM generation (traceparent/existing_trace_id bonus)')


def main():
    env = load_env()
    check_containers_and_ram()
    check_prometheus()
    check_alert_drill()
    check_langfuse_fail_open(env)
    check_langfuse(env)
    # Wait one scrape cycle so fresh LiteLLM metrics are visible to Grafana without fallback.
    time.sleep(16)
    check_grafana(env)
    log('PASS', 'CP6 Observability verification complete')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        log('FAIL', str(exc))
        sys.exit(1)
