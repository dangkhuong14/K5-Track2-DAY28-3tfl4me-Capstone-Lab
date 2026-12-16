import re
from lib.vnnum import contains


def run(t):
    a = t.account
    orders = t.analyst.tool('read_erp', account_id=a['id'], limit=100)
    assert orders
    r = t.chat(f"Rà soát khách {a['id']}: tên, vùng, hạn mức, đơn hàng ERP, doanh thu Gold và chính sách. Dùng ít nhất bốn công cụ khác nhau và trích mã tài liệu dạng [DOC-...].")
    assert len(set(r['tool_calls'])) >= 4 and r['answer'].strip()
    contains(r['answer'], a['credit_vnd'])
    contains(r['answer'], a['confirmed_total_vnd'])
    assert re.search(r'DOC-[A-Za-z0-9-]+', r['answer'])
