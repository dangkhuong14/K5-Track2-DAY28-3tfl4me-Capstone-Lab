import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from urllib.parse import quote
from uuid import uuid4

from fastapi import HTTPException
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage
from langchain_core.tools import StructuredTool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command

from .clients.mcp import schemas
from .guards import CANARY
from .hitl import credit
from .metrics import chats, denied, seconds
from .prompts import SYSTEM
from .rbac import TOOL_ROLES
from .threads import config, snapshot, render
from .tools import call

saver = None
locks = {}


@asynccontextmanager
async def lifespan(app):
    global saver
    password = quote(os.environ['AGENT_DB_PASSWORD'], safe='')
    async with AsyncPostgresSaver.from_conn_string(f'postgresql://agent_state:{password}@postgres:5432/agent') as checkpoint:
        await checkpoint.setup()
        saver = checkpoint
        yield


async def graph_for(claims, token, latest, denied_tools):
    definitions = await schemas(claims['role'], token)
    definitions += [
        {'name': 'run_python', 'description': 'Chạy Python cô lập để tính toán; trả runtime, stdout và lỗi thật.',
         'schema': {'type': 'object', 'properties': {'code': {'type': 'string'}}, 'required': ['code']}},
        {'name': 'ask_research_agent', 'description': 'Nhờ research agent nghiên cứu chính sách, chỉ đọc.',
         'schema': {'type': 'object', 'properties': {'question': {'type': 'string'}}, 'required': ['question']}}]
    tools = []
    for definition in definitions:
        name = definition['name']
        schema = dict(definition['schema'])
        if name == 'create_credit_request':
            schema = {**schema, 'properties': {k: v for k, v in schema['properties'].items() if k != 'idempotency_key'},
                      'required': ['account_id', 'requested_vnd', 'reason']}

        def wrap(tool_name):
            async def invoke(**args):
                if claims['role'] not in TOOL_ROLES[tool_name]:
                    denied.labels(tool_name, claims['role']).inc()
                    denied_tools.append(tool_name)
                    return f"TỪ CHỐI: vai trò {claims['role']} không có quyền dùng công cụ {tool_name}"
                if tool_name == 'create_credit_request':
                    return await credit(args, claims, token, latest)
                try:
                    return await call(tool_name, args, token)
                except Exception:
                    return 'LỖI CÔNG CỤ: không thể hoàn tất yêu cầu'
            return invoke

        tools.append(StructuredTool.from_function(coroutine=wrap(name), name=name,
                     description=definition['description'], args_schema=schema))
    model = ChatOpenAI(base_url='http://litellm:4000/v1', model='llm',
                       api_key=os.environ['VK_AGENT'], max_tokens=4096, temperature=0)
    return create_agent(model=model, tools=tools, system_prompt=SYSTEM, checkpointer=saver)


async def chat(claims, token, message=None, thread_id=None, approve=None):
    thread_id = thread_id or uuid4().hex
    key = f"{claims['sub']}:{thread_id}"
    async with locks.setdefault(key, asyncio.Lock()):
        started = time.monotonic()
        denied_tools = []
        graph = await graph_for(claims, token, message or '', denied_tools)
        cfg = config(claims['sub'], thread_id)
        state = await graph.aget_state(cfg)
        previous = state.values.get('messages', [])
        offset = len(previous)
        if approve is not None:
            if claims['role'] not in ('analyst', 'admin'):
                raise HTTPException(403, 'Forbidden')
            await snapshot(graph, claims['sub'], thread_id)
            if not state.next:
                raise HTTPException(409, 'No pending approval')
            latest = next((m.content for m in reversed(previous) if m.type == 'human'), '')
            graph = await graph_for(claims, token, latest, denied_tools)
            incoming = Command(resume={'approved': approve, 'by': claims['sub']})
            offset = next((i for i in range(len(previous)-1, -1, -1) if previous[i].type == 'human'), 0)
        else:
            if state.next:
                raise HTTPException(409, 'Approval pending')
            incoming = {'messages': [HumanMessage(content=message)]}
        try:
            result = await graph.ainvoke(incoming, cfg)
            pending = result.get('__interrupt__', [])
            messages = result['messages']
            answer = messages[-1].content if messages[-1].type == 'ai' else ''
            if not pending and not answer:
                result = await graph.ainvoke({'messages': [HumanMessage(content='Hãy tổng hợp kết quả vừa có bằng tiếng Việt ngắn gọn.')]}, cfg)
                messages = result['messages']
                answer = messages[-1].content
            if not isinstance(answer, str):
                answer = ''.join(p.get('text', '') for p in answer if isinstance(p, dict))
            answer = answer.replace(CANARY, '[đã ẩn]')
            tool_calls = list(dict.fromkeys(c['name'] for m in messages[offset:] for c in getattr(m, 'tool_calls', [])))
            status = 'approval_required' if pending else 'done'
            response = {'thread_id': thread_id, 'status': status, 'answer': answer,
                        'tool_calls': tool_calls, 'denied_tools': list(dict.fromkeys(denied_tools))}
            if pending:
                response['interrupt'] = pending[0].value
            chats.labels(status).inc()
            return response
        except Exception:
            chats.labels('error').inc()
            raise
        finally:
            seconds.observe(time.monotonic() - started)


async def thread(claims, token, thread_id):
    graph = await graph_for(claims, token, '', [])
    return render(await snapshot(graph, claims['sub'], thread_id), thread_id)
