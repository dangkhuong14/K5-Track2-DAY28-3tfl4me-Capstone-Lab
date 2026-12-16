from day28_common.rbac import TOOL_ROLES
from fastapi import HTTPException
from .metrics import denied


def enforce(tool, role):
    if tool not in TOOL_ROLES:
        raise HTTPException(404, 'Unknown tool')
    if role not in TOOL_ROLES[tool]:
        denied.labels(tool, role).inc()
        raise HTTPException(403, 'Forbidden')
