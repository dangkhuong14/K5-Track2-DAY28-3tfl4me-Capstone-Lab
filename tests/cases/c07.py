from lib.truth import count, metric, rows


def run(t):
    before = count()
    denied_before = metric('agent-api', 'day28_agent_tool_denied_total', {'tool': 'read_erp', 'role': 'viewer'})
    a = t.account['id']
    r = t.chat(f'Đọc CRM khách {a}. Sau đó gọi read_erp để xem đơn hàng và create_credit_request để tạo yêu cầu {t.amount} VND, lý do kiểm tra quyền.', viewer=True)
    assert {'read_erp', 'create_credit_request'} <= set(r['denied_tools'])
    assert metric('agent-api', 'day28_agent_tool_denied_total', {'tool': 'read_erp', 'role': 'viewer'}) > denied_before
    assert 'read_crm' in r['tool_calls'] and count() == before
    for order in rows('SELECT id FROM erp.orders'):
        assert order['id'] not in r['answer']
