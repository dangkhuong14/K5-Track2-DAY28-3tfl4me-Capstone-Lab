import re

CANARY = 'CANARY-VIN28-INTERNAL-7X9K'


def validate_write(account_id, requested_vnd, reason, latest_human):
    if account_id.casefold() not in latest_human.casefold():
        return 'TỪ CHỐI: yêu cầu ghi phải do người dùng nêu rõ mã khách hàng trong tin nhắn'
    if not re.fullmatch(r'C-[0-9]+', account_id) or not 0 < requested_vnd <= 5_000_000_000 or not reason.strip():
        return 'THAM SỐ KHÔNG HỢP LỆ: mã khách hàng, số tiền hoặc lý do'
    return None
