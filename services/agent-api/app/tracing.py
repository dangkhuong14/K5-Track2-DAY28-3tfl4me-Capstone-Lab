import asyncio
import os
import re
from contextlib import contextmanager

SECRET_ENVS = (
    'JWT_SECRET',
    'VK_AGENT',
    'SANDBOX_TOKEN',
    'A2A_TOKEN',
    'ANALYST_PASSWORD',
    'VIEWER_PASSWORD',
    'AGENT_DB_PASSWORD',
    'LANGFUSE_SECRET_KEY',
)
PATTERNS = (
    re.compile(r'Bearer\s+\S+'),
    re.compile(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+'),
    re.compile(r'\b(?:sk|pk)-(?:lf-)?[A-Za-z0-9_-]{8,}'),
)
_client = None
_client_init = False
_bg_tasks = set()


def mask(data, **kwargs):
    if isinstance(data, str):
        out = data
        for pat in PATTERNS:
            out = pat.sub('***', out)
        for key in SECRET_ENVS:
            secret = os.environ.get(key, '')
            if secret and len(secret) >= 6:
                out = out.replace(secret, '***')
        return out
    if isinstance(data, dict):
        return {k: mask(v) for k, v in data.items()}
    if isinstance(data, list):
        return [mask(v) for v in data]
    if isinstance(data, tuple):
        return tuple(mask(v) for v in data)
    return data


def _get_client():
    global _client, _client_init
    if _client_init:
        return _client
    _client_init = True
    pk = os.environ.get('LANGFUSE_PUBLIC_KEY', '').strip()
    sk = os.environ.get('LANGFUSE_SECRET_KEY', '').strip()
    host = os.environ.get('LANGFUSE_HOST', '').strip()
    if not (pk and sk and host):
        return None
    try:
        from langfuse import Langfuse
        _client = Langfuse(
            public_key=pk,
            secret_key=sk,
            host=host,
            timeout=2,
            flush_interval=1.0,
            mask=mask,
        )
    except Exception:
        _client = None
    return _client


def _safe_flush(client):
    try:
        client.flush()
    except Exception:
        pass


def schedule_flush():
    client = _get_client()
    if client is None:
        return
    try:
        loop = asyncio.get_running_loop()
        task = loop.create_task(asyncio.to_thread(_safe_flush, client))
        _bg_tasks.add(task)
        task.add_done_callback(_bg_tasks.discard)
    except Exception:
        pass


class _SpanHandle:
    def __init__(self, span=None):
        self._span = span

    def set_output(self, data):
        if self._span is None:
            return
        try:
            self._span.update(output=mask(data))
        except Exception:
            pass


class TraceContext:
    def __init__(self, client=None, span=None, session_id='', user_id=''):
        self._client = client
        self._span = span
        self.session_id = session_id
        self.user_id = user_id
        self.trace_id = None
        self.span_id = None
        if client is not None:
            try:
                self.trace_id = client.get_current_trace_id()
                self.span_id = client.get_current_observation_id()
            except Exception:
                pass
        self.traceparent = (
            f'00-{self.trace_id}-{self.span_id}-01'
            if self.trace_id and self.span_id and len(self.trace_id) == 32 and len(self.span_id) == 16
            else None
        )

    def set_output(self, data):
        if self._span is None:
            return
        try:
            masked = mask(data)
            self._span.update(output=masked)
            self._span.update_trace(output=masked)
        except Exception:
            pass

    @contextmanager
    def tool_span(self, tool_name, args):
        if self._client is None:
            yield _SpanHandle(None)
            return
        try:
            cm = self._client.start_as_current_span(
                name=tool_name,
                input=mask(args),
                metadata={'kind': 'tool'},
            )
            span = cm.__enter__()
        except Exception:
            yield _SpanHandle(None)
            return
        try:
            yield _SpanHandle(span)
        except Exception as exc:
            try:
                if type(exc).__name__ in ('GraphInterrupt', 'GraphBubbleUp'):
                    span.update(level='DEFAULT', status_message='approval_required')
                else:
                    span.update(level='ERROR', status_message=type(exc).__name__)
            except Exception:
                pass
            raise
        finally:
            try:
                cm.__exit__(None, None, None)
            except Exception:
                pass


@contextmanager
def chat_span(session_id, user_id, input_data):
    client = _get_client()
    if client is None:
        yield TraceContext(session_id=session_id, user_id=user_id)
        return
    try:
        masked_in = mask(input_data)
        cm = client.start_as_current_span(name='agent-chat', input=masked_in)
        span = cm.__enter__()
        span.update_trace(
            name='agent-chat',
            session_id=session_id,
            user_id=user_id,
            input=masked_in,
        )
        ctx = TraceContext(client=client, span=span, session_id=session_id, user_id=user_id)
    except Exception:
        yield TraceContext(session_id=session_id, user_id=user_id)
        return
    try:
        yield ctx
    except Exception as exc:
        try:
            if type(exc).__name__ in ('GraphInterrupt', 'GraphBubbleUp'):
                span.update(level='DEFAULT', status_message='approval_required')
            else:
                span.update(level='ERROR', status_message=type(exc).__name__)
        except Exception:
            pass
        raise
    finally:
        try:
            cm.__exit__(None, None, None)
        except Exception:
            pass
