"""Content-free load evidence; classification never changes raw HTTP counts."""
import base64
import json
import math
import re
import time
import uuid
from datetime import datetime, timezone
from contextvars import ContextVar
from pathlib import Path
import httpx

CONTEXT = ContextVar('load_request_context', default=None)


async def scoped(phase, session, function, *args):
    marker = CONTEXT.set({'phase': phase, 'session': session})
    try:
        return await function(*args)
    finally:
        CONTEXT.reset(marker)


def distinct_tokens(raw, users):
    """Decode only to prevent shared subjects; the API still authenticates JWTs."""
    selected, seen = [], set()
    for slot, token in enumerate(t.strip() for t in raw.replace('\n', ',').split(',') if t.strip()):
        try:
            part = token.split('.')[1]
            subject = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))['sub']
            if not isinstance(subject, str) or not subject:
                raise ValueError()
        except Exception:
            raise ValueError('Configured load token has no usable JWT subject; no token value is logged') from None
        if subject not in seen:
            selected.append((slot, token))
            seen.add(subject)
    if len(selected) < users:
        raise ValueError(f'{users} independent steady users require {users} distinct configured subjects; found {len(selected)}. Rate limits will not be raised.')
    return selected[:users]


def classify(events):
    burst = {e['identity'] for e in events if e['phase'] == 'burst' and e['path'] != '/api/live'}
    expected, unexpected = [], []
    for e in events:
        if e['status'] != 429:
            continue
        verified = e.get('rate_limiter_verified') is True
        single_user_burst = len(burst) == 1 and not e['identity'].startswith('UNKNOWN')
        (expected if e['phase'] == 'burst' and verified and single_user_burst else unexpected).append(e)
    return {'expected_burst_throttles': len(expected), 'unexpected_429': len(unexpected),
            'normal_traffic_429': sum(e['phase'].startswith('steady') for e in unexpected),
            'other_http_errors': sum(e['status'] >= 400 and e['status'] != 429 for e in events),
            'failures': unexpected, 'raw_429': len(expected) + len(unexpected)}


class Recorder:
    def __init__(self, path, token_slots=()):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            raise ValueError('Request evidence already exists; choose a new output path')
        self.labels = {'Bearer ' + value: f'LOADTEST_TOKENS_FILE[{slot}]' for slot, value in token_slots}
        self.events = []
        self.started = time.monotonic()
        self.started_utc = datetime.now(timezone.utc).isoformat()

    async def request(self, request):
        request.extensions['load_start'] = time.monotonic()
        request.extensions['load_id'] = uuid.uuid4().hex
        request.headers['X-FinDoc-Load-Request-ID'] = request.extensions['load_id']

    def finish(self, event, failure=None):
        if event.get('finished'):
            return
        event['finished'] = True
        event['latency_ms'] = round((time.monotonic() - event.pop('_start')) * 1000, 3)
        if failure:
            event['exception'] = type(failure).__name__
        with self.path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(event) + '\n')

    def transport_failure(self, request, failure):
        event = request.extensions.get('load_event')
        if event is None:
            context = CONTEXT.get() or {}
            event = {'request_id': request.extensions.get('load_id'), 'method': request.method,
                'path': request.url.path, 'status': 0, 'phase': context.get('phase', 'unrecorded'),
                'session': context.get('session'), 'identity': self.labels.get(request.headers.get('Authorization', ''), 'UNKNOWN_NOT_RECORDED'),
                'elapsed_s': round(time.monotonic() - self.started, 3), '_start': request.extensions.get('load_start', time.monotonic())}
            self.events.append(event)
        self.finish(event, failure)

    def answer_result(self, response, okay, reason=None):
        event = response.request.extensions.get('load_event')
        if event is not None:
            event['answer_ok'] = bool(okay)
            if reason:
                event['answer_failure'] = reason

    async def response(self, response):
        if 'load_id' not in response.request.extensions:
            await self.request(response.request)
        context = CONTEXT.get() or {}
        path = re.sub(r'(/api/(?:pages/jobs|board/runs|documents/ingestion))/[^/]+', r'\1/{id}', response.request.url.path)
        event = {'elapsed_s': round(time.monotonic() - self.started, 3),
                 'request_id': response.request.extensions['load_id'],
                 'utc': datetime.now(timezone.utc).isoformat(),
                 '_start': response.request.extensions['load_start'],
                 'method': response.request.method, 'path': path, 'status': response.status_code,
                 'phase': context.get('phase', 'unrecorded'), 'session': context.get('session'),
                 'identity': self.labels.get(response.request.headers.get('Authorization', ''), 'UNKNOWN_NOT_RECORDED')}
        if response.status_code == 429:
            verified = False
            try:
                await response.aread()
                retry = float(response.headers.get('retry-after', 'nan'))
                verified = response.json().get('error', {}).get('code') == 'rate_limited' and math.isfinite(retry) and retry >= 0
            except Exception:
                pass
            event['rate_limiter_verified'] = verified
        self.events.append(event)
        response.request.extensions['load_event'] = event
        event['headers_latency_ms'] = round((time.monotonic() - event['_start']) * 1000, 3)
        # Never save headers, tokens, subjects, queries, request bodies or responses.
        if response.is_stream_consumed:
            self.finish(event)
        else:
            response.stream = ObservedStream(response.stream, self, event)
        if response.status_code == 401:
            raise SystemExit('HTTP 401: stop the campaign and ask the user to sign in again')


class ObservedStream(httpx.AsyncByteStream):
    def __init__(self, stream, recorder, event):
        self.stream, self.recorder, self.event = stream, recorder, event

    async def __aiter__(self):
        try:
            async for chunk in self.stream:
                yield chunk
        except Exception as error:
            self.recorder.finish(self.event, error)
            raise
        finally:
            self.recorder.finish(self.event)

    async def aclose(self):
        try:
            await self.stream.aclose()
        except Exception as error:
            self.recorder.finish(self.event, error)
            raise
        finally:
            self.recorder.finish(self.event)


class RecordingClient(httpx.AsyncClient):
    def __init__(self, *, recorder, **kwargs):
        self.recorder = recorder
        super().__init__(**kwargs)

    async def send(self, request, *args, **kwargs):
        try:
            return await super().send(request, *args, **kwargs)
        except Exception as error:
            self.recorder.transport_failure(request, error)
            raise
