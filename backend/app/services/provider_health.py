"""Content-free model failure reporting; no credentials, queries or response bodies."""
from collections import Counter
from datetime import datetime, timezone
from functools import wraps
from threading import Lock
import logging
import httpx

MESSAGE = 'AI service is temporarily unavailable — please try again shortly'
_LOCK = Lock()
_COUNTS = Counter()
_LAST = None


class ProviderUnavailable(RuntimeError):
    def __init__(self, kind='not_configured', status=None, operation='model'):
        super().__init__(MESSAGE)
        self.kind, self.status, self.operation = kind, status, operation
        self.reported = False


def unavailable(exc, operation):
    global _LAST
    if isinstance(exc, ProviderUnavailable):
        error = exc
    else:
        status = getattr(exc, 'status_code', None)
        if status is None:status = getattr(getattr(exc, 'response', None), 'status_code', None)
        name = type(exc).__name__
        if status in (400,422):kind = 'invalid_request'
        elif status in (401, 403):kind = 'authentication'
        elif status == 404:kind = 'model_unavailable'
        elif status == 429:kind = 'throttled'
        elif isinstance(status, int) and (status >= 500 or status == 408):kind = 'provider_error'
        elif isinstance(exc, TimeoutError) or 'Timeout' in name:kind = 'timeout'
        elif isinstance(exc, (ConnectionError,httpx.TransportError)) or name in ('APIConnectionError','ConnectError','RemoteProtocolError'):kind = 'connection'
        else:return None
        error = ProviderUnavailable(kind, status, operation)
    if not error.reported:
        with _LOCK:
            _COUNTS['total'] += 1
            _COUNTS[error.kind] += 1
            _LAST = datetime.now(timezone.utc).isoformat()
        error.reported = True
        logging.getLogger(__name__).warning('model_provider_unavailable class=%s', type(exc).__name__)
    return error


def handle_errors(operation):
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            try:return function(*args, **kwargs)
            except Exception as exc:
                error = unavailable(exc, operation)
                if error is not None:raise error from None
                raise
        return wrapped
    return decorate


def metrics():
    with _LOCK:
        from app.core.settings import settings
        from app.core.model_provider import environment_names
        return {'provider':settings.llm_provider,'model':settings.llm_model,'configured':settings.model_configured,
                'environment_names_set':environment_names(),
                'total':_COUNTS['total'], 'by_kind':{k:v for k,v in _COUNTS.items() if k!='total'},
                'last_error_utc':_LAST, 'scope':'this API process since startup',
                'count_basis':'failed model operations after their configured retries; no question text recorded'}


def propagate(exc, operation):
    error=unavailable(exc, operation)
    if error is not None:raise error from None
