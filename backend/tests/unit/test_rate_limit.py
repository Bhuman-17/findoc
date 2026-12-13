"""Phase 6: per-user request budgets (offline, in-memory)."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import rate_limit
from app.core.rate_limit import RateLimitMiddleware, SlidingWindow, bucket_for, caller_key
from app.core.settings import settings


def test_buckets_cover_the_expensive_endpoints_only():
    assert bucket_for('POST', '/api/query') == 'chat' and bucket_for('POST', '/api/query/stream') == 'chat'
    assert bucket_for('POST', '/api/documents/upload') == 'upload' and bucket_for('POST', '/api/board/runs') == 'board'
    assert bucket_for('POST', '/api/board/runs/r1/pause') is None and bucket_for('GET', '/api/query') is None and bucket_for('GET', '/api/documents') is None


def test_sliding_window_blocks_then_recovers():
    w = SlidingWindow(seconds=60)
    assert all(w.admit('k', 3, now=t)[0] for t in (0, 1, 2))
    allowed, retry = w.admit('k', 3, now=3)
    assert not allowed and 1 <= retry <= 58
    assert w.admit('k', 3, now=61)[0] and w.admit('other', 3, now=3)[0]


def test_caller_key_never_contains_the_token():
    key = caller_key({'authorization': 'Bearer eyJhbGciOi.secret.token-value'}, '1.2.3.4')
    assert key.startswith('t:') and 'secret' not in key and 'eyJ' not in key
    assert caller_key({}, '1.2.3.4') == 'ip:1.2.3.4'


def test_middleware_returns_429_with_retry_after(monkeypatch):
    monkeypatch.setattr(settings, 'rate_limit_enabled', True)
    monkeypatch.setattr(settings, 'rate_limit_chat_per_minute', 2)
    monkeypatch.setattr(rate_limit, '_window', SlidingWindow())
    from app.services import cache_service
    monkeypatch.setattr(cache_service, 'enabled', lambda: False)
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)
    app.post('/api/query')(lambda: {'ok': True})
    app.get('/api/documents')(lambda: [])
    client = TestClient(app)
    h = {'Authorization': 'Bearer user-a-token-1234567890'}
    assert [client.post('/api/query', headers=h).status_code for _ in range(2)] == [200, 200]
    r = client.post('/api/query', headers=h)
    assert r.status_code == 429 and int(r.headers['Retry-After']) >= 1 and r.json()['error']['code'] == 'rate_limited'
    assert client.post('/api/query', headers={'Authorization': 'Bearer user-b-token-1234567890'}).status_code == 200
    assert all(client.get('/api/documents', headers=h).status_code == 200 for _ in range(5))


def test_disabled_limiter_passes_everything(monkeypatch):
    monkeypatch.setattr(settings, 'rate_limit_enabled', False)
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)
    app.post('/api/query')(lambda: {'ok': True})
    client = TestClient(app)
    assert all(client.post('/api/query').status_code == 200 for _ in range(30))
