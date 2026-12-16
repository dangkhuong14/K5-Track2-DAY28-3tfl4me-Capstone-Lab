import os
import httpx
import psycopg
from psycopg.rows import dict_row
from mcp.server.fastmcp import Context
from day28_common.mcp_server import make_server, guarded, application

mcp = make_server('mcp-data', ['describe_dataset', 'read_crm', 'read_erp', 'query_gold', 'get_lineage'])
tool = guarded(mcp, 'mcp-data')

def connection():
    return psycopg.connect(host='postgres', dbname='capstone', user='agent_app',
        password=os.environ['APP_DB_PASSWORD'], row_factory=dict_row)

def read(table, filters, limit):
    if not 1 <= limit <= 100:
        raise ValueError('limit must be 1..100')
    terms = [key + ' = %s' for key, value in filters.items() if value is not None]
    values = [value for value in filters.values() if value is not None]
    with connection() as conn:
        return conn.execute('SELECT * FROM ' + table + (' WHERE ' + ' AND '.join(terms) if terms else '')
                            + ' ORDER BY id LIMIT %s', [*values, limit]).fetchall()

async def pipeline(path, params=None):
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.get('http://pipeline:8000' + path, params=params,
            headers={'Authorization': 'Bearer ' + os.environ['PIPELINE_TOKEN']})
        response.raise_for_status()
        return response.json()

@tool
async def describe_dataset(ctx: Context, name: str | None = None) -> dict:
    """Describe CRM/ERP/Gold schemas. All roles. Optional name: accounts, orders, credit_requests, account_facts, region_summary."""
    schemas = {'accounts': ['id', 'display_name', 'region', 'segment', 'status', 'credit_vnd', 'updated_at'],
        'orders': ['id', 'account_id', 'amount_vnd', 'status', 'updated_at'],
        'credit_requests': ['id', 'account_id', 'requested_vnd', 'reason', 'status', 'idempotency_key', 'updated_at'],
        'account_facts': ['account_id', 'name', 'segment', 'region', 'credit_vnd', 'confirmed_orders', 'confirmed_total_vnd', 'open_requests', 'gold_version'],
        'region_summary': ['region', 'accounts', 'credit_vnd', 'confirmed_orders', 'confirmed_total_vnd', 'open_requests']}
    if name is not None and name not in schemas:
        raise ValueError('Unknown dataset')
    return {name: schemas[name]} if name else schemas

@tool
async def read_crm(ctx: Context, account_id: str | None = None, region: str | None = None,
                   segment: str | None = None, limit: int = 20) -> list[dict]:
    """Read crm.accounts for viewer/analyst/admin. Exact optional account_id, region, segment filters; limit 1..100. Rows: id, display_name, region, segment, status, credit_vnd, updated_at."""
    return read('crm.accounts', {'id': account_id, 'region': region, 'segment': segment}, limit)

@tool
async def read_erp(ctx: Context, account_id: str | None = None, kind: str = 'orders',
                   status: str | None = None, limit: int = 20) -> list[dict]:
    """Analyst/admin only. Read erp.orders (id, account_id, amount_vnd, status, updated_at) or credit_requests (id, account_id, requested_vnd, reason, status, idempotency_key, updated_at). kind: orders|credit_requests; exact optional account_id/status; limit 1..100."""
    if kind not in ('orders', 'credit_requests'):
        raise ValueError('Unknown ERP kind')
    return read('erp.' + kind, {'account_id': account_id, 'status': status}, limit)

@tool
async def query_gold(ctx: Context, view: str = 'account_facts', account_id: str | None = None) -> dict:
    """Viewer/analyst/admin: published Gold with gold_version. view=account_facts requires account_id; view=region_summary returns aggregate rows."""
    if view == 'account_facts' and account_id:
        from urllib.parse import quote
        result = await pipeline('/facts/' + quote(account_id, safe=''))
    elif view == 'region_summary':
        result = await pipeline('/gold/region_summary')
    else:
        raise ValueError('account_facts requires account_id; or use region_summary')
    if 'gold_version' not in result:
        raise ValueError('Missing gold_version')
    return result

@tool
async def get_lineage(ctx: Context, limit: int = 20) -> dict:
    """Viewer/analyst/admin: return pipeline lineage events (START/COMPLETE/FAIL, datasets, rowCount). limit 1..100."""
    if not 1 <= limit <= 100:
        raise ValueError('limit must be 1..100')
    return await pipeline('/lineage/events', {'limit': limit})

app = application(mcp)
