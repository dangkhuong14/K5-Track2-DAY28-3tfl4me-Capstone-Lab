import json
import os
import time
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

GROUPS = {'mcp_data': ('describe_dataset', 'read_crm', 'read_erp', 'query_gold', 'get_lineage'),
          'mcp_knowledge': ('search_documents', 'get_document'),
          'mcp_actions': ('create_credit_request',)}

_schemas = {}


async def schemas(role, token):
    cached = _schemas.get(role)
    if cached and time.monotonic() - cached[0] < 300:
        return cached[1]
    items = []
    for alias in GROUPS:
        url, headers = connection(alias, token)
        async with streamablehttp_client(url, headers=headers) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.list_tools()
                for tool in result.tools:
                    name = tool.name.split('-', 1)[-1] if tool.name.startswith('mcp_') else tool.name
                    if not any(item['name'] == name for item in items):
                        items.append({'name': name, 'description': tool.description or name,
                                      'schema': tool.inputSchema})
        if 'litellm' in url:
            break
    _schemas[role] = (time.monotonic(), items)
    return items


def connection(alias, token):
    if os.environ.get('MCP_VIA_GATEWAY', 'true').lower() == 'true':
        return 'http://litellm:4000/mcp/', {
            'Authorization': 'Bearer ' + os.environ['VK_AGENT'],
            **{'x-mcp-' + name + '-authorization': 'Bearer ' + token for name in GROUPS}}
    return 'http://' + alias.replace('_', '-') + ':8000/mcp', {'Authorization': 'Bearer ' + token}


async def invoke(tool, args, token):
    alias = next(name for name, tools in GROUPS.items() if tool in tools)
    url, headers = connection(alias, token)
    name = alias + '-' + tool if 'litellm' in url else tool
    async with streamablehttp_client(url, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)
            if result.isError:
                raise ValueError('MCP tool failed')
            if result.structuredContent is not None:
                return result.structuredContent.get('result', result.structuredContent)
            values = [json.loads(part.text) for part in result.content if part.type == 'text']
            return values[0] if len(values) == 1 else values
