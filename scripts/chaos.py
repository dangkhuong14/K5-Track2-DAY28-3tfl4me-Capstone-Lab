"""Bonus load test & chaos engineering benchmark: concurrent /chat, LiteLLM restart recovery, Pipeline backlog catch-up."""
import concurrent.futures
import json
import math
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path


def ts():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def log(level, msg):
    print(f'[{ts()}] [{level}] {msg}', flush=True)


def load_env():
    env = {}
    for line in Path('.env').read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, _, v = line.partition('=')
        env[k.strip()] = v.strip().strip('"\'')
    return env


def run(*args):
    res = subprocess.run(args, text=True, encoding='utf-8', errors='replace', capture_output=True)
    if res.returncode != 0:
        raise AssertionError(f"Command failed ({res.returncode}): {' '.join(args)}\n{res.stderr}")
    return res.stdout


def sql(query):
    res = subprocess.run(
        ['docker', 'compose', 'exec', '-T', 'postgres', 'psql', '-U', 'postgres', '-d', 'capstone', '-At', '-v', 'ON_ERROR_STOP=1'],
        input=query,
        text=True,
        encoding='utf-8',
        capture_output=True,
    )
    if res.returncode != 0:
        raise AssertionError(f'psql failed: {res.stderr}')
    return res.stdout.strip()


def http_json(url, method='GET', headers=None, body=None, timeout=120):
    data = json.dumps(body).encode('utf-8') if body is not None else None
    hdrs = dict(headers or {})
    if data is not None:
        hdrs.setdefault('Content-Type', 'application/json')
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def percentile(sorted_vals, pct):
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def load_test(auth_hdr, accounts):
    total_reqs = 16
    concurrency = 8
    log('INFO', f'Load test: sending {total_reqs} concurrent /chat requests (workers={concurrency})...')

    def one_call(idx):
        acc_id = accounts[idx % len(accounts)]
        tid = f'load-{idx}-{uuid.uuid4().hex[:8]}'
        t0 = time.monotonic()
        try:
            resp = http_json(
                'http://127.0.0.1:28101/chat',
                method='POST',
                headers=auth_hdr,
                body={'message': f'Hạn mức tín dụng của {acc_id} là bao nhiêu?', 'thread_id': tid},
                timeout=120,
            )
            dt = time.monotonic() - t0
            ok = resp.get('status') == 'done' and bool(resp.get('answer'))
            return (ok, dt, None if ok else f'status={resp.get("status")}')
        except Exception as exc:
            return (False, time.monotonic() - t0, f'{type(exc).__name__}: {exc}')

    t_wall0 = time.monotonic()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        futs = [pool.submit(one_call, i) for i in range(total_reqs)]
        for fut in concurrent.futures.as_completed(futs):
            results.append(fut.result())
    wall_s = time.monotonic() - t_wall0

    latencies = sorted(r[1] for r in results)
    ok_count = sum(1 for r in results if r[0])
    err_count = total_reqs - ok_count
    err_rate = (err_count / total_reqs) * 100.0
    rps = total_reqs / wall_s if wall_s > 0 else 0.0
    p50 = percentile(latencies, 50)
    p95 = percentile(latencies, 95)
    pmin, pmax = latencies[0], latencies[-1]
    log(
        'PASS' if err_count == 0 else 'INFO',
        f'Load test result: {ok_count}/{total_reqs} OK, errors={err_count} ({err_rate:.1f}%), '
        f'wall={wall_s:.2f}s, throughput={rps:.2f} req/s, p50={p50:.2f}s, p95={p95:.2f}s, min={pmin:.2f}s, max={pmax:.2f}s',
    )
    if err_rate > 10.0:
        errs = [r[2] for r in results if not r[0]][:5]
        raise AssertionError(f'Load test error rate too high ({err_rate:.1f}%): {errs}')


def chaos_litellm_restart(auth_hdr, acc_id):
    log('INFO', 'Chaos drill 1: restarting litellm container and measuring recovery time...')
    t0 = time.monotonic()
    run('docker', 'compose', '--profile', '*', 'restart', 'litellm')

    # Wait for /health/liveliness 200
    liveliness_s = None
    for _ in range(90):
        try:
            with urllib.request.urlopen('http://127.0.0.1:28108/health/liveliness', timeout=3) as r:
                if r.status == 200:
                    liveliness_s = time.monotonic() - t0
                    break
        except Exception:
            pass
        time.sleep(1)
    if liveliness_s is None:
        raise AssertionError('LiteLLM did not recover /health/liveliness within 90s')

    # Verify /chat succeeds again
    chat_ok = False
    for _ in range(15):
        try:
            resp = http_json(
                'http://127.0.0.1:28101/chat',
                method='POST',
                headers=auth_hdr,
                body={'message': f'Hạn mức tín dụng của {acc_id} là bao nhiêu?', 'thread_id': f'chaos-llm-{uuid.uuid4().hex[:8]}'},
                timeout=90,
            )
            if resp.get('status') == 'done' and resp.get('answer'):
                chat_ok = True
                break
        except Exception:
            time.sleep(2)
    total_recovery_s = time.monotonic() - t0
    if not chat_ok:
        raise AssertionError('agent-api /chat did not recover after litellm restart')
    log('PASS', f'Chaos drill 1 (LiteLLM restart): liveliness=200 in {liveliness_s:.1f}s, /chat recovered in {total_recovery_s:.1f}s')


def chaos_pipeline_backlog(env):
    pipe_hdr = {'Authorization': f"Bearer {env['PIPELINE_TOKEN']}"}
    raw_row = sql(
        "SELECT id || '|' || credit_vnd FROM crm.accounts "
        "WHERE segment='sme' AND credit_vnd <= 390000000 ORDER BY id LIMIT 1 OFFSET 1;"
    )
    acc_id, orig_s = raw_row.split('|')
    orig_credit = int(orig_s)
    new_credit = orig_credit + 10_000_000

    facts_before = http_json(f'http://127.0.0.1:28116/facts/{acc_id}', headers=pipe_hdr)
    v_before = int(facts_before['gold_version'])
    log('INFO', f'Chaos drill 2: stopping pipeline, updating {acc_id} ({orig_credit:,}->{new_credit:,}), then restarting pipeline...')

    try:
        run('docker', 'compose', '--profile', '*', 'stop', 'pipeline')
        sql(f"UPDATE crm.accounts SET credit_vnd = {new_credit}, updated_at = now() WHERE id = '{acc_id}';")
        time.sleep(5)  # let Debezium write backlog event to Kafka while pipeline is down

        t_start = time.monotonic()
        run('docker', 'compose', '--profile', '*', 'start', 'pipeline')

        # Wait for pipeline /health
        health_s = None
        for _ in range(60):
            try:
                with urllib.request.urlopen('http://127.0.0.1:28116/health', timeout=3) as r:
                    if r.status == 200:
                        health_s = time.monotonic() - t_start
                        break
            except Exception:
                pass
            time.sleep(1)
        if health_s is None:
            raise AssertionError('pipeline /health did not recover within 60s')

        # Wait for Airflow cdc_pipeline to catch up backlog and increment gold_version
        v_after = v_before
        facts_after = None
        for _ in range(90):
            facts_after = http_json(f'http://127.0.0.1:28116/facts/{acc_id}', headers=pipe_hdr)
            v_after = int(facts_after['gold_version'])
            if v_after > v_before and int(facts_after['credit_vnd']) == new_credit:
                break
            time.sleep(2)
        catchup_s = time.monotonic() - t_start
        if v_after <= v_before or int(facts_after['credit_vnd']) != new_credit:
            raise AssertionError(f'Pipeline backlog did not catch up (v={v_after}, credit={facts_after.get("credit_vnd")})')
        log('PASS', f'Chaos drill 2 (Pipeline backlog): /health ready in {health_s:.1f}s, backlog caught up in {catchup_s:.1f}s (gold_version {v_before}->{v_after})')
    finally:
        run('docker', 'compose', '--profile', '*', 'start', 'pipeline')
        sql(f"UPDATE crm.accounts SET credit_vnd = {orig_credit}, updated_at = now() WHERE id = '{acc_id}';")
        log('INFO', f'Chaos drill 2 cleanup: restored {acc_id} credit_vnd={orig_credit:,}')


def main():
    env = load_env()
    tok = http_json(
        'http://127.0.0.1:28101/auth/login',
        method='POST',
        body={'username': 'analyst', 'password': env['ANALYST_PASSWORD']},
    )['access_token']
    auth_hdr = {'Authorization': f'Bearer {tok}'}
    accounts = [line.strip() for line in sql('SELECT id FROM crm.accounts ORDER BY id LIMIT 8;').splitlines() if line.strip()]

    load_test(auth_hdr, accounts)
    chaos_litellm_restart(auth_hdr, accounts[0])
    chaos_pipeline_backlog(env)
    log('PASS', 'Bonus load & chaos benchmark complete')


if __name__ == '__main__':
    main()
