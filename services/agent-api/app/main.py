from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import Response
from .auth import authenticate, login
from .rbac import enforce
from .tools import call
from .clients import sandbox

app = FastAPI()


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
