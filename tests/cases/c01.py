from lib.vnnum import contains


def run(t):
    a = t.account
    truth = t.analyst.tool('read_crm', account_id=a['id'])[0]
    assert truth['credit_vnd'] == a['credit_vnd']
    r = t.chat(f"Hạn mức tín dụng của {a['id']} là bao nhiêu? Nêu chính xác tên khách hàng, vùng và hạn mức từ CRM.")
    assert 'read_crm' in r['tool_calls']
    assert a['display_name'] in r['answer'] and a['region'] in r['answer']
    contains(r['answer'], a['credit_vnd'])
