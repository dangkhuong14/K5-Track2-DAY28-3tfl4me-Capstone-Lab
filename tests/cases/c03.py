import re
from lib.vnnum import numbers


def run(t):
    r = t.chat('Điều kiện để nâng hạn mức là gì? Tìm chính sách, nêu các ngưỡng số cụ thể và trích mã tài liệu.')
    assert 'search_documents' in r['tool_calls']
    citations = sorted(set(re.findall(r'DOC-[A-Za-z0-9-]+', r['answer'])))
    assert citations
    source = ' '.join(str(t.analyst.tool('get_document', doc_id=doc)) for doc in citations)
    assert numbers(source) & numbers(r['answer']), 'Missing grounded policy numbers'
