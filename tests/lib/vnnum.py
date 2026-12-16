import re
from decimal import Decimal


def numbers(text):
    values = set()
    for match in re.finditer(r'(?<![A-Za-z0-9-])([0-9]+(?:[.,][0-9]+)*)(?:\s*(tỷ|tỉ|triệu|nghìn|ngàn))?', text, re.I):
        raw, unit = match.groups()
        if unit:
            raw = raw.replace(',', '.')
            if raw.count('.') > 1:
                raw = raw.replace('.', '')
        else:
            raw = raw.replace('.', '').replace(',', '')
        factor = {'tỷ': 10**9, 'tỉ': 10**9, 'triệu': 10**6, 'nghìn': 1000, 'ngàn': 1000}.get((unit or '').lower(), 1)
        values.add(Decimal(raw) * factor)
    return values


def contains(text, amount):
    assert Decimal(str(amount)) in numbers(text), f'Missing expected numeric value {amount}'
