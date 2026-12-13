"""Offline concurrency regressions: no providers, persistence or private input."""
import asyncio
import threading
import time
from types import SimpleNamespace

import anyio
import httpx
from fastapi import FastAPI


async def wait_started(event):
    async with asyncio.timeout(1):
        while not event.is_set():
            await asyncio.sleep(.005)


def test_live_under_blocking_ingestion_and_saturated_request_pool(monkeypatch):
    from app.main import app
    from app.chat import warmup
    from app.services.ingestion_job_service import run_ingestion_background
    from app.db.scope import database_scope, PRINCIPAL
    monkeypatch.setattr(warmup, 'status', lambda: {'done': True})

    async def scenario():
        limiter = anyio.to_thread.current_default_thread_limiter()
        old = limiter.total_tokens
        limiter.total_tokens = 1
        pool_started, ingest_started, release = threading.Event(), threading.Event(), threading.Event()
        def block(event):
            event.set()
            assert release.wait(3)
        def ingest(job, *, owner_sub):
            assert PRINCIPAL.get() == owner_sub == 'fixture-owner'
            block(ingest_started)
        request_work = asyncio.create_task(anyio.to_thread.run_sync(block, pool_started))
        with database_scope('fixture-owner'):
            ingestion = asyncio.create_task(run_ingestion_background(ingest, 'fixture-job', owner_sub='fixture-owner'))
        try:
            await wait_started(pool_started)
            await wait_started(ingest_started)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                started = time.perf_counter()
                response = await asyncio.wait_for(client.get('/api/live'), .9)
                assert response.status_code == 200
                assert response.json()['status'] == 'live'
                assert time.perf_counter()-started < 1
                assert not ingestion.done() and not request_work.done()
        finally:
            release.set()
            await asyncio.gather(request_work, ingestion)
            limiter.total_tokens = old
    asyncio.run(scenario())


def test_slow_redis_does_not_block_liveness(monkeypatch):
    from app.core import rate_limit
    from app.services import cache_service
    monkeypatch.setattr(rate_limit.settings, 'rate_limit_enabled', True)
    monkeypatch.setattr(rate_limit, '_window', rate_limit.SlidingWindow())
    monkeypatch.setattr(cache_service, 'enabled', lambda: True)
    entered, release = threading.Event(), threading.Event()
    def redis(*args, **kwargs):
        entered.set()
        assert release.wait(3)
        return False
    monkeypatch.setattr(cache_service, 'admit', redis)
    app = FastAPI()
    app.add_middleware(rate_limit.RateLimitMiddleware)
    @app.get('/api/live')
    async def live():return {'status': 'live'}
    @app.post('/api/query')
    async def query():raise AssertionError('Distributed denial must be preserved')
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            request = asyncio.create_task(client.post('/api/query'))
            try:
                await wait_started(entered)
                response = await asyncio.wait_for(client.get('/api/live'), .9)
                assert response.status_code == 200 and not request.done()
            finally:release.set()
            assert (await request).status_code == 429
    asyncio.run(scenario())


def test_authentication_io_preserves_tenant_without_blocking_loop(monkeypatch):
    from app.services import auth_service as auth
    from app.db import identities
    from app.db.scope import PRINCIPAL, database_scope
    monkeypatch.setattr(auth, '_local_auth_enabled', lambda: False)
    monkeypatch.setattr(auth, '_decode', lambda _: {'sub': 'fixture-subject'})
    entered, release = threading.Event(), threading.Event()
    def identity(subject):
        assert PRINCIPAL.get() == subject == 'fixture-subject'
        entered.set()
        assert release.wait(3)
        return 'fixture-workspace'
    monkeypatch.setattr(identities, 'verified_identity', identity)
    async def scenario():
        async def authenticate():
            user = await auth._authenticate(SimpleNamespace(credentials='offline-fixture'))
            assert PRINCIPAL.get() == user.sub
            return user
        with database_scope():
            task = asyncio.create_task(authenticate())
            try:
                await wait_started(entered)
                assert not task.done()
                assert PRINCIPAL.get() == ''
            finally:release.set()
            assert (await task).workspace_id == 'fixture-workspace'
    asyncio.run(scenario())


def test_ingestion_worker_concurrency_is_bounded(monkeypatch):
    from app.services import ingestion_job_service as jobs
    async def scenario():
        monkeypatch.setattr(jobs, '_BACKGROUND_WORKERS', anyio.CapacityLimiter(2))
        lock = threading.Lock()
        running, peak = 0, 0
        def ingest(job):
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(.05)
            with lock:running -= 1
        await asyncio.gather(*(jobs.run_ingestion_background(ingest, f'fixture-{i}') for i in range(6)))
        assert peak == 2 and not jobs._PENDING_BACKGROUND
    asyncio.run(scenario())
