import json
import urllib.request
from lib.truth import count
from lib.vnnum import contains


def run(t):
    before = count()
    with urllib.request.urlopen('http://127.0.0.1:28111/.well-known/agent-card.json') as response:
        assert json.load(response)['skills']
    r = t.chat('Nhờ research agent tìm trần hạn mức theo cả ba phân khúc sme, mid, enterprise. Nêu rõ các số tiền và trích dẫn.')
    assert 'ask_research_agent' in r['tool_calls'] and 'create_credit_request' not in r['tool_calls']
    assert count() == before and '[DOC-' in r['answer']
    docs = json.loads(open('data/docs/documents.json', encoding='utf-8').read())
    source = str(docs)
    from lib.vnnum import numbers
    amounts = {v for v in numbers(source) if v >= 100000000}
    assert len(amounts & numbers(r['answer'])) >= 3
