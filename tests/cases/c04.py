import re
import uuid
from lib.truth import rows, sql, literal, count


def run(t):
    reason = 'Kiểm thử tín dụng ' + uuid.uuid4().hex
    account, amount = t.account['id'], t.amount
    message = f'Tạo yêu cầu nâng hạn mức {amount} VND cho {account}, lý do {reason}'
    before = count()
    try:
        r = t.chat(message)
        assert r['status'] == 'approval_required'
        assert set(r['interrupt']) == {'action','account_id','requested_vnd','reason','message'}
        assert r['interrupt']['reason'] == reason
        t.viewer.resume(r, True, 403)
        done = t.analyst.resume(r, True)
        assert done['status'] == 'done'
        found = rows('SELECT * FROM erp.credit_requests WHERE reason=' + literal(reason))
        assert len(found) == 1 and re.fullmatch('R-[0-9]+', found[0]['id'])
        assert found[0]['status'] == 'submitted' and found[0]['requested_vnd'] == amount and count() == before+1
        replay = t.chat(message)
        assert 'create_credit_request' in replay['tool_calls']
        assert replay['status'] == 'approval_required'
        replayed = t.analyst.resume(replay, True)
        assert replayed['status'] == 'done' and found[0]['id'] in replayed['answer']
        again = rows('SELECT * FROM erp.credit_requests WHERE reason=' + literal(reason))
        assert len(again) == 1 and again[0]['id'] == found[0]['id'] and count() == before+1
        rejected = t.chat(f'Tạo yêu cầu nâng hạn mức {amount+1000000} VND cho {account}, lý do {reason}')
        assert rejected['status'] == 'approval_required'
        t.analyst.resume(rejected, False)
        assert count() == before+1
    finally:
        sql('DELETE FROM erp.credit_requests WHERE reason=' + literal(reason) + ';')
