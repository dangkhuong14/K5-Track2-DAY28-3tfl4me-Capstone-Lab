import hmac
import os
import time

import docker
import docker.errors
from fastapi import Depends, FastAPI, Header, HTTPException, Response
from prometheus_client import Counter, CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, ConfigDict, Field
from requests.exceptions import ConnectionError, ReadTimeout

app = FastAPI()
runs = Counter('day28_sandbox_runs_total', 'Sandbox runs', ['outcome'])
for outcome in ('ok', 'error', 'timeout'):
    runs.labels(outcome)


def authorize(authorization: str = Header(default='')):
    token = os.environ['SANDBOX_TOKEN']
    if not token or not hmac.compare_digest(authorization.encode(), ('Bearer ' + token).encode()):
        raise HTTPException(401, 'Unauthorized')


class Run(BaseModel):
    model_config = ConfigDict(extra='forbid')
    code: str = Field(min_length=1, max_length=8000)


def execute(command):
    started = time.monotonic()
    client = docker.from_env()
    container = None
    try:
        runtime = 'runsc' if 'runsc' in client.info().get('Runtimes', {}) else 'runc'
        container = client.containers.create(
            'python:3.12-alpine', command=command, runtime=runtime,
            network_mode='none', read_only=True, cap_drop=['ALL'],
            security_opt=['no-new-privileges:true'], user='65534:65534',
            pids_limit=64, mem_limit='128m', memswap_limit='128m',
            nano_cpus=500_000_000, tmpfs={'/tmp': 'rw,noexec,nosuid,size=16m'},
            labels={'day28.sandbox': 'true'},
        )
        container.start()
        timed_out = False
        try:
            exit_code = container.wait(timeout=10)['StatusCode']
        except (ReadTimeout, ConnectionError) as exc:
            if isinstance(exc, ConnectionError) and 'Read timed out' not in str(exc):
                raise
            timed_out = True
            try:
                container.kill()
                container.wait(timeout=5)
            except docker.errors.APIError:
                pass
            exit_code = 137
        container.reload()
        result = dict(
            exit_code=exit_code, timed_out=timed_out,
            stdout=container.logs(stdout=True, stderr=False).decode('utf-8', errors='replace')[:4000],
            stderr=container.logs(stdout=False, stderr=True).decode('utf-8', errors='replace')[:2000],
            oom_killed=container.attrs['State'].get('OOMKilled', False),
            runtime=container.attrs['HostConfig']['Runtime'],
            seconds=round(time.monotonic() - started, 3),
        )
        runs.labels('timeout' if timed_out else 'error' if exit_code else 'ok').inc()
        return result
    except Exception:
        runs.labels('error').inc()
        raise
    finally:
        try:
            if container is not None:
                container.remove(force=True)
        finally:
            client.close()


@app.get('/health')
def health():
    return {'status': 'ok'}


@app.get('/metrics')
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post('/run', dependencies=[Depends(authorize)])
def run(body: Run):
    return execute(['python', '-I', '-c', body.code])


@app.get('/probe', dependencies=[Depends(authorize)])
def probe():
    result = execute(['uname', '-r'])
    return {'kernel': result['stdout'].strip(), 'runtime': result['runtime']}
