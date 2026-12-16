from prometheus_client import Counter, Histogram
from day28_common.auth import ROLES
from day28_common.rbac import TOOL_ROLES

denied = Counter('day28_agent_tool_denied_total', 'Denied tools', ['tool', 'role'])
calls = Counter('day28_agent_tool_calls_total', 'Tool calls', ['tool'])
chats = Counter('day28_agent_chats_total', 'Chats', ['outcome'])
seconds = Histogram('day28_agent_chat_seconds', 'Chat duration')
for tool in TOOL_ROLES:
    calls.labels(tool)
    for role in ROLES:
        denied.labels(tool, role)
for outcome in ('done', 'approval_required', 'error'):
    chats.labels(outcome)
