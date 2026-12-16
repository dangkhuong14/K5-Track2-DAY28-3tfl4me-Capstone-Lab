import os
import psycopg
from psycopg.rows import dict_row
from mcp.server.fastmcp import Context
from day28_common.credit import request_id, validate_credit
from day28_common.mcp_server import make_server, guarded, application

mcp = make_server('mcp-actions', ['create_credit_request'])

@guarded(mcp, 'mcp-actions')
async def create_credit_request(ctx: Context, account_id: str, requested_vnd: int,
                                reason: str, idempotency_key: str) -> dict:
    """Analyst/admin only: submit a credit request for an existing CRM account. requested_vnd: integer >0, <=5 billion VND; nonempty reason; idempotency_key: 8..80 characters. Same key replays the original request. Returns request_id, status, created, idempotent_replay."""
    validate_credit(requested_vnd, reason, idempotency_key)
    with psycopg.connect(host='postgres', dbname='capstone', user='agent_app',
            password=os.environ['APP_DB_PASSWORD'], row_factory=dict_row) as conn:
        if not conn.execute('SELECT id FROM crm.accounts WHERE id = %s', (account_id,)).fetchone():
            raise ValueError('Account does not exist')
        row = conn.execute('''INSERT INTO erp.credit_requests
            (id, account_id, requested_vnd, reason, status, idempotency_key)
            VALUES (%s, %s, %s, %s, 'submitted', %s)
            ON CONFLICT (idempotency_key) DO NOTHING RETURNING id AS request_id, status''',
            (request_id(idempotency_key), account_id, requested_vnd, reason, idempotency_key)).fetchone()
        created = row is not None
        if not created:
            row = conn.execute('SELECT id AS request_id, status FROM erp.credit_requests WHERE idempotency_key = %s',
                               (idempotency_key,)).fetchone()
        return {**row, 'created': created, 'idempotent_replay': not created}

app = application(mcp)
