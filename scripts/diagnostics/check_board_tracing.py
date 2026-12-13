"""One bounded existing-project Langfuse connectivity and trace round-trip probe."""
import json
from pathlib import Path
import time
from app.services.langfuse_service import get_client, start_trace

result = {'sdk': '4.17.0', 'mode': 'live-existing-project'}
started = time.perf_counter()
try:
    client = get_client()
    if client is None:
        result.update(status='BLOCKED', reason='Langfuse not configured or disabled')
    else:
        result['authenticated'] = bool(client.auth_check())
        trace = start_trace('findoc-board-stabilization-probe', metadata={'mode':'diagnostic', 'contains_document_content':False})
        result['span_created'] = trace.span is not None
        result['trace_id'] = trace.trace_id
        trace.end()
        client.flush()
        try:
            stored = client.api.trace.get(trace.trace_id)
            result['trace_retrieved'] = stored.id == trace.trace_id
        except Exception as exc:
            result.update(trace_retrieved=False, read_error_type=type(exc).__name__)
        result['status'] = 'PASS' if result.get('authenticated') and result.get('span_created') and result.get('trace_retrieved') else 'PARTIAL'
except Exception as exc:
    result.update(status='BLOCKED', error_type=type(exc).__name__)
result['duration_seconds'] = round(time.perf_counter()-started,3)
p = Path('.findoc/diagnostics/langfuse-probe.json')
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result))
