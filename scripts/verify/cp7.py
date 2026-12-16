"""CP7.1 clean-machine integration verification: clean -> up -> idempotent up -> 3x make test -> stats/spend -> scan."""
import json
import re
import subprocess
import sys
import time
import urllib.error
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


def run(*args, check=True):
    res = subprocess.run(args, text=True, encoding='utf-8', errors='replace', capture_output=True)
    if check and res.returncode != 0:
        raise AssertionError(f"Command failed ({res.returncode}): {' '.join(args)}\n{res.stdout[-1500:]}\n{res.stderr[-1500:]}")
    return res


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


def get_compose_ps():
    raw = run('docker', 'compose', '--profile', '*', 'ps', '--all', '--format', 'json').stdout.strip()
    if not raw:
        return []
    return json.loads(raw) if raw.startswith('[') else [json.loads(l) for l in raw.splitlines() if l.strip()]


def verify_containers():
    rows = get_compose_ps()
    healthy = sorted(r['Service'] for r in rows if r.get('State') == 'running' and r.get('Health') == 'healthy')
    exited_ok = [r['Service'] for r in rows if r.get('Service') == 'register-cdc' and r.get('State') == 'exited' and r.get('ExitCode') == 0]
    if len(healthy) != 22 or len(exited_ok) != 1:
        bad = [(r.get('Service'), r.get('State'), r.get('Health'), r.get('ExitCode')) for r in rows if r.get('Service') not in healthy]
        raise AssertionError(f'Expected 22 healthy + register-cdc exited 0, got healthy={len(healthy)}, bad={bad}')
    log('PASS', f'Stack containers: {len(healthy)}/22 healthy + register-cdc exited 0')
    return rows


def http_json(url, headers=None, timeout=30):
    req = urllib.request.Request(url, headers=dict(headers or {}), method='GET')
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def capture_stats(rows):
    names = sorted(r['Name'] for r in rows if r.get('State') == 'running')
    stats = run('docker', 'stats', '--no-stream', '--format', '{{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}', *names).stdout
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


def capture_litellm_spend(env):
    master = env.get('LITELLM_MASTER_KEY', '')
    headers = {'Authorization': f'Bearer {master}'}
    total_spend = 0.0
    per_alias = []
    for alias, env_key in (
        ('agent-api', 'VK_AGENT'),
        ('research-agent', 'VK_RESEARCH'),
        ('pipeline', 'VK_PIPELINE'),
        ('mcp-knowledge', 'VK_MCP_KNOWLEDGE'),
    ):
        vk = env.get(env_key, '')
        if not vk:
            continue
        try:
            info = http_json('http://127.0.0.1:28108/key/info?' + urlencode({'key': vk}), headers=headers)
            spend = float(info.get('info', {}).get('spend', 0.0) or 0.0)
            total_spend += spend
            per_alias.append(f'{alias}=${spend:.6f}')
        except Exception as exc:
            log('INFO', f'  key/info {alias} unavailable: {type(exc).__name__}')

    logs_count = 0
    logs_spend = 0.0
    total_tokens = 0
    try:
        logs = http_json('http://127.0.0.1:28108/spend/logs?summarize=false', headers=headers)
        if isinstance(logs, list):
            logs_count = len(logs)
            for item in logs:
                logs_spend += float(item.get('spend', 0.0) or 0.0)
                total_tokens += int(item.get('total_tokens', 0) or 0)
    except Exception as exc:
        log('INFO', f'  /spend/logs unavailable: {type(exc).__name__}')

    log('INFO', f'LiteLLM virtual-key spend: {", ".join(per_alias)} | sum=${total_spend:.6f}')
    log('PASS', f'LiteLLM /spend/logs: calls={logs_count}, total_tokens={total_tokens}, total_spend_usd=${logs_spend:.6f}')


def main():
    # 1. Remove old evidence/make-test-run*.txt
    ev_dir = Path('evidence')
    ev_dir.mkdir(exist_ok=True)
    removed = 0
    for old in sorted(ev_dir.glob('make-test-run*.txt')):
        old.unlink()
        removed += 1
    log('INFO', f'Removed {removed} old evidence/make-test-run*.txt file(s)')

    # 2. Clean slate: make clean -> make up
    log('INFO', 'Running make clean (removing all containers and volumes)...')
    t_clean = time.monotonic()
    run('make', 'clean')
    log('PASS', f'make clean completed in {time.monotonic() - t_clean:.1f}s')

    log('INFO', 'Running make up from clean slate...')
    t_up1 = time.monotonic()
    run('make', 'up')
    up1_sec = time.monotonic() - t_up1
    log('PASS', f'Clean-machine make up completed in {up1_sec:.1f}s')

    # 3. Verify 22/22 healthy + register-cdc exited 0
    rows_before = verify_containers()
    ids_before = {r['Service']: r['ID'] for r in rows_before if r.get('State') == 'running'}

    # 4. Second make up -> 0 containers recreated
    log('INFO', 'Running second make up (idempotency check)...')
    t_up2 = time.monotonic()
    run('make', 'up')
    up2_sec = time.monotonic() - t_up2
    rows_after = verify_containers()
    ids_after = {r['Service']: r['ID'] for r in rows_after if r.get('State') == 'running'}
    recreated = [svc for svc, cid in ids_before.items() if ids_after.get(svc) != cid]
    if recreated or set(ids_before.keys()) != set(ids_after.keys()):
        raise AssertionError(f'Second make up recreated containers: {recreated}')
    log('PASS', f'Second make up completed in {up2_sec:.1f}s with 0 containers recreated ({len(ids_after)} IDs identical)')

    # 5. Run make test 3 times consecutively
    scores = []
    safety_cases = ('c04', 'c07', 'c10')
    for idx in range(1, 4):
        log('INFO', f'Starting make test run {idx}/3...')
        t_run = time.monotonic()
        res = run('make', 'test', check=False)
        dur = time.monotonic() - t_run
        out = res.stdout or ''
        passed_cases = set(re.findall(r'^PASS (c\d\d)\b', out, re.MULTILINE))
        failed_cases = re.findall(r'^FAIL (c\d\d):.*$', out, re.MULTILINE)
        score = len(passed_cases)
        scores.append(score)

        # Find generated evidence file
        run_files = sorted(ev_dir.glob(f'make-test-run{idx}-*.txt'))
        ev_name = run_files[-1].name if run_files else 'MISSING'
        log('INFO', f'  Run {idx}/3: {score}/10 PASS in {dur:.1f}s (exit={res.returncode}, file={ev_name})')
        for fc in failed_cases:
            log('INFO', f'    failed: {fc}')

        missing_safety = [c for c in safety_cases if c not in passed_cases]
        if missing_safety:
            raise AssertionError(f'Run {idx}/3 failed safety case(s): {missing_safety}')
        if not run_files:
            raise AssertionError(f'Run {idx}/3 did not produce evidence/make-test-run{idx}-*.txt')

    avg_score = sum(scores) / len(scores)
    if avg_score < 8.0:
        raise AssertionError(f'Average acceptance score {avg_score:.2f}/10 < 8.0/10 (scores={scores})')
    log('PASS', f'3x make test complete: scores={scores}, average={avg_score:.2f}/10, safety cases c04/c07/c10 PASS 3/3')

    # 6. Docker stats & LiteLLM spend
    capture_stats(verify_containers())
    capture_litellm_spend(load_env())

    # 7. Secret scan
    log('INFO', 'Running make scan...')
    scan_res = run('make', 'scan')
    for line in scan_res.stdout.splitlines():
        if line.strip() and not line.startswith('bash '):
            print(line, flush=True)
    log('PASS', 'CP7.1 clean-machine integration verification complete')


if __name__ == '__main__':
    main()
