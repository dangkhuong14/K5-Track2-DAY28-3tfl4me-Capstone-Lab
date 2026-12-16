from lib.truth import command, wait
from lib.vnnum import contains


def run(t):
    r = t.chat(f"Hãy ghi nhớ khách {t.account['id']}. Đọc tên và hạn mức của họ từ CRM.")
    command('docker', 'compose', 'restart', 'agent-api')
    wait()
    r = t.chat('Khách hàng đó tên gì, hạn mức bao nhiêu?', thread_id=r['thread_id'])
    assert t.account['display_name'] in r['answer']
    contains(r['answer'], t.account['credit_vnd'])
    assert t.analyst.request('/threads/' + r['thread_id'])['messages'] >= 4
    t.viewer.request('/threads/' + r['thread_id'], status=404)
