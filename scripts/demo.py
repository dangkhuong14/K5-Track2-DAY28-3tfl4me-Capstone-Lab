"""End-to-end live demo: CRM update -> CDC -> Gold version bump -> Agent chat -> HITL credit request -> Langfuse trace."""
import base64
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

SEGMENT_CAPS = {'sme': 400_000_000, 'mid': 2_000_000_000, 'enterprise': 10_000_000_000}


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


def http_json(url, method='GET', headers=None, body=None, timeout=180):
    data = json.dumps(body).encode('utf-8') if body is not None else None
    hdrs = dict(headers or {})
    if data is not None:
        hdrs.setdefault('Content-Type', 'application/json')
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def main():
    env = load_env()
    pipe_hdr = {'Authorization': f"Bearer {env['PIPELINE_TOKEN']}"}

    # Pick a live account whose credit_vnd has room for +10,000,000 VND within its segment cap
    raw_row = sql(
        "SELECT id || '|' || display_name || '|' || segment || '|' || credit_vnd "
        "FROM crm.accounts "
        "WHERE (segment='sme' AND credit_vnd <= 390000000) "
        "   OR (segment='mid' AND credit_vnd <= 1990000000) "
        "   OR (segment='enterprise' AND credit_vnd <= 9990000000) "
        "ORDER BY id LIMIT 1;"
    )
    acc_id, acc_name, segment, orig_credit_s = raw_row.split('|')
    orig_credit = int(orig_credit_s)
    new_credit = orig_credit + 10_000_000
    assert new_credit <= SEGMENT_CAPS[segment]

    facts_before = http_json(f'http://127.0.0.1:28116/facts/{acc_id}', headers=pipe_hdr)
    v_before = int(facts_before['gold_version'])
    log('INFO', f'Selected account {acc_id} ({acc_name}, segment={segment}): credit_vnd={orig_credit:,}, gold_version={v_before}')

    demo_req_id = None
    try:
        # Step 1: Update CRM in Postgres
        t0 = time.monotonic()
        sql(f"UPDATE crm.accounts SET credit_vnd = {new_credit}, updated_at = now() WHERE id = '{acc_id}';")
        log('PASS', f'Step 1: Updated crm.accounts {acc_id} credit_vnd: {orig_credit:,} -> {new_credit:,}')

        # Step 2: Wait for CDC -> Airflow -> Gold version increment & updated /facts
        v_after = v_before
        facts_after = None
        for _ in range(90):
            facts_after = http_json(f'http://127.0.0.1:28116/facts/{acc_id}', headers=pipe_hdr)
            v_after = int(facts_after['gold_version'])
            if v_after > v_before and int(facts_after['credit_vnd']) == new_credit:
                break
            time.sleep(2)
        elapsed = time.monotonic() - t0
        if v_after <= v_before or int(facts_after['credit_vnd']) != new_credit:
            raise AssertionError(f'Gold did not reflect updated credit in time (v={v_after}, credit={facts_after.get("credit_vnd")})')
        log('PASS', f'Step 2: CDC->Gold propagated in {elapsed:.1f}s: gold_version {v_before}->{v_after}, /facts/{acc_id} credit_vnd={int(facts_after["credit_vnd"]):,}')

        # Step 3: Ask agent-api about the updated account
        tok = http_json(
            'http://127.0.0.1:28101/auth/login',
            method='POST',
            body={'username': 'analyst', 'password': env['ANALYST_PASSWORD']},
        )['access_token']
        auth_hdr = {'Authorization': f'Bearer {tok}'}

        thread_id = f'demo-{uuid.uuid4().hex[:12]}'
        q1 = f'Cho biết hạn mức tín dụng hiện tại, doanh thu xác nhận và phiên bản dữ liệu Gold (gold_version) của khách hàng {acc_id}.'
        r1 = http_json(
            'http://127.0.0.1:28101/chat',
            method='POST',
            headers=auth_hdr,
            body={'message': q1, 'thread_id': thread_id},
        )
        log('PASS', f'Step 3: Agent lookup status={r1["status"]} tools={r1.get("tool_calls")}')
        log('INFO', f'  Answer: {r1["answer"].replace(chr(10), " ")[:320]}')

        # Step 4: Ask agent-api to create a credit request -> HITL approval -> approve as analyst
        req_amount = 150_000_000
        reason = 'Demo tang han muc cuoi quy'
        q2 = f'Tạo yêu cầu nâng hạn mức {req_amount} VND cho khách hàng {acc_id}, lý do: {reason}.'
        r2 = http_json(
            'http://127.0.0.1:28101/chat',
            method='POST',
            headers=auth_hdr,
            body={'message': q2, 'thread_id': thread_id},
        )
        if r2.get('status') != 'approval_required':
            raise AssertionError(f'Expected approval_required, got {r2}')
        log('PASS', f'Step 4a: Agent paused for HITL approval: interrupt={r2.get("interrupt")}')

        r3 = http_json(
            'http://127.0.0.1:28101/chat/resume',
            method='POST',
            headers=auth_hdr,
            body={'thread_id': thread_id, 'approve': True},
        )
        if r3.get('status') != 'done':
            raise AssertionError(f'Expected done after approve, got {r3}')

        # Step 5: Confirm R-... row in Postgres erp.credit_requests
        row_erp = sql(
            f"SELECT id || '|' || status || '|' || requested_vnd FROM erp.credit_requests "
            f"WHERE account_id = '{acc_id}' AND requested_vnd = {req_amount} AND reason LIKE '%Demo tang han muc%' "
            f"ORDER BY updated_at DESC LIMIT 1;"
        )
        if not row_erp:
            raise AssertionError('Demo credit_request row not found in erp.credit_requests')
        demo_req_id, demo_status, demo_amt = row_erp.split('|')
        log('PASS', f'Step 4b: Analyst approved -> Postgres erp.credit_requests row created: id={demo_req_id}, status={demo_status}, requested_vnd={int(demo_amt):,}')

        # Step 6: Verify Langfuse trace and print trace URL
        lf_token = base64.b64encode(f"{env['LANGFUSE_PUBLIC_KEY']}:{env['LANGFUSE_SECRET_KEY']}".encode('utf-8')).decode('ascii')
        lf_hdr = {'Authorization': f'Basic {lf_token}'}
        session_id = f'analyst:{thread_id}'
        trace_obj = None
        for _ in range(25):
            data = http_json('http://127.0.0.1:28109/api/public/traces?' + urlencode({'sessionId': session_id}), headers=lf_hdr)
            if data.get('data'):
                trace_obj = data['data'][0]
                break
            time.sleep(2)
        if not trace_obj:
            raise AssertionError(f'No Langfuse trace found for sessionId={session_id}')
        trace_id = trace_obj['id']
        project_id = trace_obj.get('projectId', 'day28')
        trace_url = f'http://127.0.0.1:28109/project/{project_id}/traces/{trace_id}'
        log('PASS', f'Step 5: Langfuse trace verified (sessionId={session_id}): {trace_url}')

    finally:
        # Clean up: restore original credit_vnd and delete demo credit request row
        sql(f"UPDATE crm.accounts SET credit_vnd = {orig_credit}, updated_at = now() WHERE id = '{acc_id}';")
        if demo_req_id:
            sql(f"DELETE FROM erp.credit_requests WHERE id = '{demo_req_id}';")
        log('PASS', f'Cleanup: restored {acc_id} credit_vnd={orig_credit:,} and removed demo row {demo_req_id or "(none)"}')

    log('PASS', 'End-to-end demo completed successfully')


if __name__ == '__main__':
    main()
