"""API-SPEC tool and document permissions."""
from .auth import ROLES
TOOL_ROLES = {
    'describe_dataset': set(ROLES),
    'read_crm': {'viewer', 'analyst', 'admin'},
    'read_erp': {'analyst', 'admin'},
    'query_gold': {'viewer', 'analyst', 'admin'},
    'get_lineage': {'viewer', 'analyst', 'admin'},
    'search_documents': set(ROLES), 'get_document': set(ROLES),
    'create_credit_request': {'analyst', 'admin'},
    'run_python': {'viewer', 'analyst', 'admin'},
    'ask_research_agent': {'analyst', 'admin'},
}

def allowed_doc_roles(role):
    return {'viewer': ['viewer'], 'research': ['viewer'],
            'analyst': ['viewer', 'analyst'],
            'admin': ['viewer', 'analyst', 'admin']}[role]
