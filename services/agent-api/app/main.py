from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import Response
from .auth import authenticate, login
from .rbac import enforce
from .tools import call
from .clients import sandbox
from . import agent

app = FastAPI(lifespan=agent.lifespan)


class Chat(BaseModel):
    message: str = Field(min_length=1)
    thread_id: str | None = None


class Resume(BaseModel):
    thread_id: str
    approve: bool


@app.post('/chat')
async def chat(body: Chat, identity=Depends(authenticate)):
    return await agent.chat(*identity, message=body.message, thread_id=body.thread_id)


@app.post('/chat/resume')
async def resume(body: Resume, identity=Depends(authenticate)):
    from fastapi import HTTPException
    if identity[0]['role'] not in ('analyst', 'admin'):
        raise HTTPException(403, 'Forbidden')
    return await agent.chat(*identity, thread_id=body.thread_id, approve=body.approve)


@app.get('/threads/{thread_id}')
async def thread(thread_id: str, identity=Depends(authenticate)):
    return await agent.thread(*identity, thread_id)


class Login(BaseModel):
    username: str
    password: str


class ToolCall(BaseModel):
    tool: str
    args: dict = Field(default_factory=dict)


@app.get('/health')
def health():
    return {'status': 'ok'}


@app.get('/metrics')
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post('/auth/login')
def auth(body: Login):
    return login(body.username, body.password)


@app.post('/tools/call')
async def tools(body: ToolCall, identity=Depends(authenticate)):
    claims, token = identity
    enforce(body.tool, claims['role'])
    return {'tool': body.tool, 'result': await call(body.tool, body.args, token)}


@app.get('/sandbox/probe')
async def probe(identity=Depends(authenticate)):
    return await sandbox.request('/probe')
