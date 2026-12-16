from .clients import mcp, sandbox, a2a
from .metrics import calls


async def call(tool, args, token):
    calls.labels(tool).inc()
    if tool == 'run_python':
        return await sandbox.request('/run', args['code'])
    if tool == 'ask_research_agent':
        return await a2a.ask(args['question'])
    return await mcp.invoke(tool, args, token)
