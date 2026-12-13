"""Bounded Redis L2 cache. No credentials, access decisions or executable payloads.

Private callers must reauthorize their source set before looking up a result.
Identity contains source/permission/model/prompt/formula versions, not just text.
An outage changes performance only; calculations and authorization remain local.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import monotonic, perf_counter, sleep, time
from urllib.parse import urlsplit
import json
import os
import re
import shlex
import uuid

from app.core.settings import settings
from app.db.scope import PRINCIPAL
from app.services.performance import measure

SCHEMA = 'cache-v1'
MAX_PAYLOAD = 128 * 1024
_METRICS = Counter()
_LOCK = Lock()
_CIRCUIT_UNTIL = 0.0


@lru_cache(maxsize=16)
def _code_digest(revisions):
    digest=sha256()
    for name,_,_ in revisions:
        digest.update(Path(name).read_bytes())
    return digest.hexdigest()


def code_version(*paths):
    files=sorted({p for value in paths for p in
        (Path(value).rglob('*.py') if Path(value).is_dir() else [Path(value)])})
    return _code_digest(tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in files))


def enabled():
    return settings.redis_enabled and bool(settings.redis_url) and os.environ.get('FINDOC_CLOUD_IO_DISABLED', '').lower() not in {'1', 'true'}


def _count(name, amount=1):
    with _LOCK:
        _METRICS[name] += amount


def metrics():
    with _LOCK:
        out = dict(_METRICS)
    hits, misses = out.get('hits', 0), out.get('misses', 0)
    return {**out, 'enabled': enabled(), 'scope': 'this API/worker process since startup',
        'hit_rate': hits / (hits + misses) if hits + misses else None,
        'actual_provider_cost': None, 'actual_model_cost': None, 'estimated_token_savings': None,
        'cost_note': 'Provider usage remains in existing billing records; no saved tokens or monetary savings are inferred.',
        'remote_memory_bytes': None, 'remote_command_quota': None,
        'quota_note': 'Local command counts are attempts, not Upstash account-wide billing. Use the Upstash console for memory and free-tier quota.'}


@lru_cache(maxsize=1)
def client():
    if not enabled():
        raise RuntimeError('Redis cache disabled')
    url=connection_url(settings.redis_url)
    endpoint = urlsplit(url)
    if endpoint.scheme != 'rediss' or not endpoint.hostname or not endpoint.password:
        raise RuntimeError('Remote Redis requires TLS and authentication')
    import redis
    return redis.Redis.from_url(url, socket_connect_timeout=1.0,
        socket_timeout=1.0, max_connections=8, ssl_cert_reqs='required',
        decode_responses=False, retry_on_timeout=False, health_check_interval=0)


def connection_url(value):
    """Accept a URL or the exact copied Upstash TLS CLI example as DATA only.

    Never executes a shell command or writes the original environment file.
    Reject every extra token/flag rather than interpreting arbitrary commands.
    """
    value=value.strip()
    if value.startswith('redis-cli'):
        try:tokens=shlex.split(value)
        except ValueError:raise RuntimeError('Invalid Redis connection configuration') from None
        if len(tokens)!=4 or tokens[:3]!=['redis-cli','--tls','-u']:
            raise RuntimeError('Expected a TLS Redis URL, not an executable command')
        value=tokens[3]
        if value.startswith('redis://'):value='rediss://'+value[len('redis://'):]
    return value


def identity_key(kind, identity, *, owner=None):
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,40}', kind):
        raise ValueError('Unsupported cache category')
    if owner is not None and (not owner or PRINCIPAL.get() != owner):
        raise PermissionError('Private cache owner mismatch')
    namespace = sha256(settings.redis_key_prefix.encode()).hexdigest()[:16]
    environment = re.sub(r'[^a-zA-Z0-9_-]', '_', settings.app_env)[:32]
    payload = json.dumps({'schema': SCHEMA, 'owner': owner or 'public', 'identity': identity, **({'provider': settings.llm_provider, 'model': settings.llm_model}
                            if kind in {'answer', 'answers', 'retrieval-ranking', 'embeddings'} else {})},
                         sort_keys=True, separators=(',', ':'), allow_nan=False, default=str)
    return f'findoc:{namespace}:{environment}:{SCHEMA}:{kind}:' + sha256(payload.encode()).hexdigest()


def _call(fn, default=None):
    global _CIRCUIT_UNTIL
    if not enabled() or monotonic() < _CIRCUIT_UNTIL:
        return default
    started = perf_counter()
    _count('command_attempts')
    try:
        with measure('redis_cache'):
            return fn(client())
    except Exception:
        _count('failures')
        # No exception text, keys, URLs or cached content in logs or metrics.
        with _LOCK:
            _CIRCUIT_UNTIL = monotonic() + 30
        return default
    finally:
        _count('command_latency_ms', round((perf_counter() - started) * 1000, 3))


def get(kind, identity, *, owner=None):
    key = identity_key(kind, identity, owner=owner)
    raw = _call(lambda conn: conn.get(key))
    if raw is None:
        if enabled(): _count('misses')
        return None
    try:
        if len(raw) > MAX_PAYLOAD: raise ValueError('Oversized cached value')
        def reject_constant(value):raise ValueError('Non-finite cache value')
        envelope = json.loads(raw,parse_constant=reject_constant)
        if envelope.get('schema') != SCHEMA or 'value' not in envelope: raise ValueError('Stale cache schema')
        if envelope.get('expires_at',0)<=time():raise ValueError('Expired cache value')
        _count('hits'); _count('bytes_read', len(raw))
        return envelope['value']
    except (ValueError, TypeError, AttributeError):
        _count('invalid_payloads'); _count('misses')
        return None


def put(kind, identity, value, *, ttl, owner=None):
    key = identity_key(kind, identity, owner=owner)
    if not enabled(): return False
    try:
        seconds=min(max(1,int(ttl)),86400)
        raw = json.dumps({'schema': SCHEMA, 'value': value,'expires_at':time()+seconds}, allow_nan=False,
                         separators=(',', ':')).encode()
    except (ValueError, TypeError):
        _count('uncacheable'); return False
    if len(raw) > MAX_PAYLOAD:
        _count('oversized_skips'); return False
    result = bool(_call(lambda conn: conn.set(key, raw, ex=seconds), False))
    if result: _count('writes'); _count('bytes_written', len(raw))
    return result


def invalidate(kind, identity, *, owner=None):
    key = identity_key(kind, identity, owner=owner)
    return bool(_call(lambda conn: conn.delete(key), False))


def admit(bucket, *, limit, seconds):
    """Atomic distributed budget. On outage retain the existing local guard."""
    key=identity_key('request-budget',{'bucket':bucket,'limit':limit,'seconds':seconds})
    script="local n=redis.call('incr',KEYS[1]); if n == 1 then redis.call('expire',KEYS[1],ARGV[1]) end; return n"
    count=_call(lambda conn: conn.eval(script,1,key,str(seconds)),None)
    return count is None or count <= limit


@contextmanager
def lease(kind, identity, *, owner=None, seconds=60):
    """Distributed stampede lease; explicit owner token prevents deleting successors."""
    key = identity_key(kind, identity, owner=owner) + ':lock'
    token = uuid.uuid4().hex
    # None means the cache failed open, so the approved service may still execute.
    acquired = _call(lambda conn: bool(conn.set(key, token, nx=True, ex=seconds)), None)
    try:
        yield acquired is not False
    finally:
        if acquired:
            _call(lambda conn: conn.eval("if redis.call('get',KEYS[1]) == ARGV[1] then return redis.call('del',KEYS[1]) else return 0 end", 1, key, token))


def get_or_compute(kind, identity, compute, *, ttl, owner=None, wait_seconds=0.15):
    """No unbounded waits or cache dependency; losers may compute after a short wait."""
    cached = get(kind, identity, owner=owner)
    if cached is not None: return cached
    with lease(kind, identity, owner=owner) as acquired:
        if not acquired:
            sleep(min(max(wait_seconds, 0), 0.25))
            cached = get(kind, identity, owner=owner)
            if cached is not None: return cached
            _count('stampede_wait_exhausted')
        value = compute()
        put(kind, identity, value, ttl=ttl, owner=owner)
        return value


def reserve_paid_window(kind, identity, *, seconds):
    """Fail closed. Reservation expires naturally; never release it after the call."""
    key=identity_key(kind,identity)
    return _call(lambda conn:bool(conn.set(key,b'1',nx=True,ex=seconds)),False) is True
