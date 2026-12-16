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
from .guards import scrub
from .hitl import credit
from .metrics import chats, denied, seconds
from .prompts import SYSTEM
from .rbac import TOOL_ROLES
from .threads import config, snapshot, render
from .tools import call
from .tracing import TraceContext, chat_span, schedule_flush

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


async def graph_for(claims, token, latest, denied_tools, trace=None):
    trace = trace or TraceContext()
    definitions = await schemas(claims['role'], token)
    definitions += [
        {'name': 'run_python', 'description': 'Chạy mã Python cô lập (python -c, không phải REPL); BẮT BUỘC dùng print(...) để in kết quả ra stdout; trả về runtime (runc/runsc), stdout và lỗi thật.',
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
                with trace.tool_span(tool_name, args) as tspan:
                    if claims['role'] not in TOOL_ROLES[tool_name]:
                        denied.labels(tool_name, claims['role']).inc()
                        denied_tools.append(tool_name)
                        out = f"TỪ CHỐI: vai trò {claims['role']} không có quyền dùng công cụ {tool_name}"
                        tspan.set_output(out)
                        return out
                    if tool_name == 'create_credit_request':
                        out = await credit(args, claims, token, latest)
                        tspan.set_output(out)
                        return out
                    try:
                        out = await call(tool_name, args, token)
                        tspan.set_output(out)
                        return out
                    except Exception:
                        out = 'LỖI CÔNG CỤ: không thể hoàn tất yêu cầu'
                        tspan.set_output(out)
                        return out
            return invoke

        tools.append(StructuredTool.from_function(coroutine=wrap(name), name=name,
                     description=definition['description'], args_schema=schema))
    # Link LiteLLM's Langfuse generation under this agent-chat trace via W3C traceparent
    # plus LiteLLM metadata (existing_trace_id + parent_observation_id).
    llm_kwargs = {}
    if trace.traceparent:
        llm_kwargs['default_headers'] = {'traceparent': trace.traceparent}
    if trace.trace_id:
        llm_kwargs['extra_body'] = {
            'metadata': {
                'existing_trace_id': trace.trace_id,
                'trace_id': trace.trace_id,
                'parent_observation_id': trace.span_id,
                'session_id': trace.session_id,
                'trace_user_id': trace.user_id,
            }
        }
    model = ChatOpenAI(base_url='http://litellm:4000/v1', model='llm',
                       api_key=os.environ['VK_AGENT'], max_tokens=4096, temperature=0, **llm_kwargs)
    return create_agent(model=model, tools=tools, system_prompt=SYSTEM, checkpointer=saver)


async def chat(claims, token, message=None, thread_id=None, approve=None):
    thread_id = thread_id or uuid4().hex
    key = f"{claims['sub']}:{thread_id}"
    session_id = f"{claims['role']}:{thread_id}"
    try:
        async with locks.setdefault(key, asyncio.Lock()):
            started = time.monotonic()
            denied_tools = []
            with chat_span(session_id, claims['sub'], {'message': message, 'approve': approve}) as trace:
                graph = await graph_for(claims, token, message or '', denied_tools, trace=trace)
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
                    graph = await graph_for(claims, token, latest, denied_tools, trace=trace)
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
                    answer = scrub(answer)
                    tool_calls = list(dict.fromkeys(c['name'] for m in messages[offset:] for c in getattr(m, 'tool_calls', [])))
                    status = 'approval_required' if pending else 'done'
                    response = {'thread_id': thread_id, 'status': status, 'answer': answer,
                                'tool_calls': tool_calls, 'denied_tools': list(dict.fromkeys(denied_tools))}
                    if pending:
                        response['interrupt'] = pending[0].value
                    trace.set_output(response)
                    chats.labels(status).inc()
                    return response
                except Exception:
                    chats.labels('error').inc()
                    raise
                finally:
                    seconds.observe(time.monotonic() - started)
    finally:
        schedule_flush()


async def thread(claims, token, thread_id):
    graph = await graph_for(claims, token, '', [])
    return render(await snapshot(graph, claims['sub'], thread_id), thread_id)
