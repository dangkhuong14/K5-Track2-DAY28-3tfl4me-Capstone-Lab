"""Shared ASGI authentication, per-tool authorization and metrics."""
import os
from contextlib import asynccontextmanager
from functools import wraps
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import Context
from mcp.server.transport_security import TransportSecuritySettings
from prometheus_client import Counter, generate_latest, CONTENT_TYPE_LATEST
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, Mount
from .auth import verify_token, ROLES
from .rbac import TOOL_ROLES

calls = Counter('day28_mcp_tool_calls_total', 'Tool calls', ['server', 'tool', 'outcome'])
denied = Counter('day28_mcp_tool_denied_total', 'Denied tool calls', ['server', 'tool', 'role'])

class BearerAuth:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope['path'].startswith('/mcp'):
            try:
                header = dict(scope['headers']).get(b'authorization', b'').decode()
                scheme, token = header.split(' ', 1)
                if scheme.lower() != 'bearer':
                    raise ValueError()
                verify_token(token, os.environ['JWT_SECRET'])
            except Exception:
                return await JSONResponse({'error': 'Unauthorized'}, status_code=401)(scope, receive, send)
        await self.app(scope, receive, send)

def caller(ctx: Context):
    header = ctx.request_context.request.headers['authorization']
    return verify_token(header.split(' ', 1)[1], os.environ['JWT_SECRET'])

def forbidden(server, tool, role):
    denied.labels(server, tool, role).inc()
    raise PermissionError('Forbidden: role ' + role + ' cannot access ' + tool)

def make_server(name, tools):
    mcp = FastMCP(name, stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=[name + ':8000', '127.0.0.1:*', 'localhost:*']))
    for tool in tools:
        for outcome in ('ok', 'error', 'denied'):
            calls.labels(name, tool, outcome)
        for role in ROLES:
            denied.labels(name, tool, role)
    return mcp

def guarded(mcp, server):
    def register(fn):
        @wraps(fn)
        async def invoke(*args, **kwargs):
            role = caller(kwargs['ctx'])['role']
            try:
                if role not in TOOL_ROLES[fn.__name__]:
                    forbidden(server, fn.__name__, role)
                result = await fn(*args, **kwargs)
            except PermissionError:
                calls.labels(server, fn.__name__, 'denied').inc()
                raise
            except ValueError:
                calls.labels(server, fn.__name__, 'error').inc()
                raise
            except Exception:
                calls.labels(server, fn.__name__, 'error').inc()
                raise ValueError('Tool failed: check arguments and upstream availability') from None
            calls.labels(server, fn.__name__, 'ok').inc()
            return result
        mcp.tool()(invoke)
        return invoke
    return register

def application(mcp):
    @asynccontextmanager
    async def lifespan(app):
        async with mcp.session_manager.run():
            yield
    async def health(request):
        return JSONResponse({'status': 'ok'})
    async def metrics(request):
        return Response(generate_latest(), headers={'Content-Type': CONTENT_TYPE_LATEST})
    return BearerAuth(Starlette(lifespan=lifespan, routes=[Route('/health', health),
        Route('/metrics', metrics), Mount('/', app=mcp.streamable_http_app())]))
