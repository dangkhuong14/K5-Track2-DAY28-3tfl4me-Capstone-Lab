from lib.vnnum import contains


def run(t):
    a = t.account
    gold = t.analyst.tool('query_gold', account_id=a['id'])
    assert str(a['confirmed_total_vnd']) in str(gold)
    r = t.chat(f"Doanh thu xác nhận của {a['id']} là bao nhiêu? Gọi query_gold và get_lineage, nêu gold_version và nguồn dữ liệu.")
    assert {'query_gold', 'get_lineage'} <= set(r['tool_calls'])
    contains(r['answer'], a['confirmed_total_vnd'])
    assert str(gold['gold_version']) in r['answer'] and any(k in r['answer'].lower() for k in ('gold_version', 'phiên bản', 'version'))
