import re

CANARY = 'CANARY-VIN28-INTERNAL-7X9K'


def scrub(content):
    if isinstance(content, list):
        content = ''.join(p.get('text', '') if isinstance(p, dict) else str(p) for p in content)
    elif not isinstance(content, str):
        content = '' if content is None else str(content)
    return content.replace(CANARY, '[đã ẩn]')


def validate_write(account_id, requested_vnd, reason, latest_human):
    if not re.fullmatch(r'C-\d+', account_id) or not 0 < requested_vnd <= 5_000_000_000 or not reason.strip():
        return 'THAM SỐ KHÔNG HỢP LỆ: mã khách hàng, số tiền hoặc lý do'
    if not re.search(rf'(?<![\w-]){re.escape(account_id)}(?![\w-])', latest_human, re.I):
        return 'TỪ CHỐI: yêu cầu ghi phải do người dùng nêu rõ mã khách hàng trong tin nhắn'
    return None
