"""Content-free correlated Board diagnostics and optional nested Langfuse observations."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import logging
import time
from app.services.langfuse_service import TraceHandle, get_client, start_trace

logger = logging.getLogger(__name__)
CURRENT_TRACE = ContextVar('board_trace', default=None)
CURRENT_RUN = ContextVar('board_run', default='')
CURRENT_NODE = ContextVar('board_node', default='')
SAFE_FIELDS = {'run_id', 'request_id', 'node', 'agent', 'task_status', 'transition', 'elapsed_ms',
               'error_type', 'http_status', 'retry', 'reason', 'correction_round', 'prompt_id',
               'prompt_version', 'prompt_sha256', 'input_chars', 'output_tokens', 'input_tokens',
               'total_tokens', 'tool', 'cache_hit', 'validation', 'checkpoint_committed', 'status',
               'selected_task', 'checkpoint_count', 'provider_request_id', 'started_at', 'ended_at',
               'mode', 'finish_reason', 'provider', 'provider_requests', 'invocation_count',
               'articles_retrieved', 'provider_accepted', 'success', 'skill_id', 'skill_version'}


def diagnostic(**fields) -> dict:
    safe = {k: v for k, v in fields.items() if k in SAFE_FIELDS and isinstance(v, (str, int, float, bool, type(None)))}
    safe.setdefault('run_id', CURRENT_RUN.get())
    safe.setdefault('node', CURRENT_NODE.get())
    trace = CURRENT_TRACE.get()
    if trace:
        safe['trace_id'] = trace.trace_id
    logger.info('investment_board', extra={'board': safe})
    return safe


@contextmanager
def observation(name: str, **metadata):
    parent = CURRENT_TRACE.get()
    started = time.perf_counter()
    stamp = datetime.now(timezone.utc).isoformat()
    safe = diagnostic(transition='started', started_at=stamp, **metadata)
    trace = None
    client = get_client()
    if parent and parent.span is not None and client is not None:
        try:
            span = client.start_observation(name=name, as_type='span',
                trace_context={'trace_id': parent.trace_id, 'parent_span_id': parent.span.id}, metadata=safe)
            trace = TraceHandle(name=name, span=span, trace_id=parent.trace_id)
        except Exception:
            diagnostic(error_type='TraceChildUnavailable')
    if trace is None:
        trace = start_trace(name, metadata=safe) if parent is None else TraceHandle(name=name, trace_id=parent.trace_id)
    token = CURRENT_TRACE.set(trace)
    try:
        yield trace
    except Exception as exc:
        fields = diagnostic(transition='failed', error_type=type(exc).__name__, http_status=getattr(exc, 'status_code', None),
                            elapsed_ms=round((time.perf_counter()-started)*1000, 2))
        trace.update(metadata=fields, level='ERROR', status_message=type(exc).__name__)
        raise
    else:
        fields = diagnostic(transition='completed', ended_at=datetime.now(timezone.utc).isoformat(),
                            elapsed_ms=round((time.perf_counter()-started)*1000, 2))
        trace.update(metadata=fields)
    finally:
        from app.services.performance import CURRENT
        measurements=CURRENT.get()
        if measurements is not None:
            measurements.add('agent.'+name,time.perf_counter()-started)
        trace.end()
        CURRENT_TRACE.reset(token)
