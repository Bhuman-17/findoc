"""Opt-in diagnostic observers; delegates every limiter decision unchanged."""
import json
import threading
import time
from collections import defaultdict, deque
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

REQUEST = ContextVar('load_server_request', default=None)


class Receipts:
    def __init__(self, path, labels):
        self.path, self.labels = Path(path), labels
        self.lock = threading.Lock()
        self.attempts = defaultdict(deque)
        if self.path.exists():
            raise ValueError('Server limiter receipts already exist')

    def emit(self, record):
        with self.lock, self.path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(record) + '\n')

    def identity(self, key):
        bucket, caller = key.split(':', 1)
        return bucket, self.labels.get(caller, 'UNKNOWN_NOT_RECORDED')

    def observe_window(self, window):
        original = window.admit
        serial = threading.Lock()
        def admit(key, limit, now=None):
            # The original limiter already serializes admissions. This observer
            # additionally keeps its before/after receipt atomic; no decision,
            # quota, clock argument or retry result is changed.
            with serial:
                instant = time.monotonic() if now is None else now
                with window._lock:
                    before = sum(t >= instant - window.seconds for t in window._hits.get(key, ()))
                own = self.attempts[key]
                while own and own[0] < instant - window.seconds:
                    own.popleft()
                own.append(instant)
                result = original(key, limit, now=instant)
                bucket, identity = self.identity(key)
                self.emit({**(REQUEST.get() or {}), 'kind':'local_window',
                    'utc':datetime.now(timezone.utc).isoformat(), 'monotonic_s':instant,
                    'bucket':bucket, 'identity':identity, 'limit':limit,
                    'window_seconds':window.seconds, 'admitted_before':before,
                    'own_attempts_in_window_including_this':len(own),
                    'allowed':result[0], 'retry_after_s':result[1]})
                return result
        window.admit = admit

    def observe_distributed(self, original):
        def admit(key, *, limit, seconds):
            result = original(key, limit=limit, seconds=seconds)
            if key.startswith('rate:'):
                bucket, identity = self.identity(key[len('rate:'):])
                self.emit({**(REQUEST.get() or {}), 'kind':'distributed_window',
                    'utc':datetime.now(timezone.utc).isoformat(), 'monotonic_s':time.monotonic(),
                    'bucket':bucket, 'identity':identity, 'limit':limit,
                    'window_seconds':seconds, 'allowed':bool(result)})
            return result
        return admit
