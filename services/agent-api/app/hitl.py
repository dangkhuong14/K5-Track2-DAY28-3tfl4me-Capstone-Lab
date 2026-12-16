import hashlib
import unicodedata
from langgraph.types import interrupt
from .guards import validate_write
from .tools import call


async def credit(args, claims, token, latest_human):
    error = validate_write(args['account_id'], args['requested_vnd'], args['reason'], latest_human)
    if error:
        return error
    payload = {'action': 'create_credit_request', **args,
               'message': 'Bạn có phê duyệt yêu cầu nâng hạn mức này không?'}
    decision = interrupt(payload)
    if not decision.get('approved'):
        return 'Người duyệt đã từ chối'
    if decision.get('by') != claims['sub']:
        return 'TỪ CHỐI: người duyệt không sở hữu hội thoại'
    reason = ' '.join(unicodedata.normalize('NFKC', args['reason']).casefold().split())
    key = hashlib.sha256(f"{claims['sub']}|{args['account_id']}|{int(args['requested_vnd'])}|{reason}".encode('utf-8')).hexdigest()[:40]
    return await call('create_credit_request', {**args, 'idempotency_key': key}, token)
