"""Render Starter (512 MB) fit, offline: chat concurrency gate, ingestion queue, lazy heavy imports."""
import asyncio
import subprocess
import sys
import threading
from pathlib import Path

from app.core.chat_gate import ChatConcurrencyMiddleware

BACKEND = Path(__file__).resolve().parents[2]


def _app(hold: asyncio.Event, started: list):
    async def app(scope, receive, send):
        started.append(scope["path"])
        await hold.wait()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"part", "more_body": True})
        await send({"type": "http.response.body", "body": b"end"})
    return app


async def _call(mw, path="/api/query/stream", method="POST"):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)
    await mw({"type": "http", "method": method, "path": path}, receive, send)
    return sent


def test_extra_chats_wait_then_get_a_friendly_busy_reply():
    async def run():
        hold, started = asyncio.Event(), []
        mw = ChatConcurrencyMiddleware(_app(hold, started), limit=2, wait_s=0.2)
        first = [asyncio.create_task(_call(mw)) for _ in range(2)]
        await asyncio.sleep(0.05)
        busy = await _call(mw)                       # third waits 0.2 s, then 503
        assert busy[0]["status"] == 503 and (b"retry-after", b"3") in busy[0]["headers"]
        assert b'"code": "busy"' in busy[1]["body"]
        hold.set()
        done = await asyncio.gather(*first)
        assert all(d[0]["status"] == 200 for d in done)
        after = await _call(mw)                      # slots released after the streamed body ended
        assert after[0]["status"] == 200 and len(started) == 3
    asyncio.run(run())


def test_non_chat_routes_and_unlimited_mode_pass_straight_through():
    async def run():
        hold, started = asyncio.Event(), []
        hold.set()
        mw = ChatConcurrencyMiddleware(_app(hold, started), limit=1, wait_s=0.01)
        assert (await _call(mw, "/api/live", "GET"))[0]["status"] == 200
        open_mw = ChatConcurrencyMiddleware(_app(hold, started), limit=0, wait_s=0)
        results = await asyncio.gather(*[_call(open_mw) for _ in range(5)])
        assert all(r[0]["status"] == 200 for r in results)
    asyncio.run(run())


def test_one_ingestion_at_a_time_queues_the_rest(monkeypatch):
    from app.core.settings import settings
    from app.services import ingestion_job_service as jobs
    monkeypatch.setattr(settings, "max_concurrent_ingestions", 1)
    monkeypatch.setattr(jobs, "_INGESTION_GATE", None)
    statuses, running, peak, lock = [], [0], [0], threading.Lock()
    monkeypatch.setattr(jobs, "update_ingestion_job", lambda uid, **kw: statuses.append((uid, kw.get("status"))))
    release = threading.Event()

    def work(uid):
        with jobs._ingestion_slot(uid):
            with lock:
                running[0] += 1; peak[0] = max(peak[0], running[0])
            release.wait(2)
            with lock:
                running[0] -= 1
    threads = [threading.Thread(target=work, args=(f"job{i}",)) for i in range(3)]
    for t in threads:
        t.start()
    threading.Event().wait(0.2)
    release.set()
    for t in threads:
        t.join(5)
    assert peak[0] == 1 and sum(1 for _, s in statuses if s == "queued") == 2


def test_heavy_libraries_are_not_imported_at_startup():
    code = ("import sys, app.main; heavy=['llama_index','pandas','scipy','docx','openpyxl','reportlab','pptx'];"
            "print(','.join(m for m in heavy if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, timeout=300,
                         env={**__import__('os').environ, "FINDOC_CLOUD_IO_DISABLED": "1", "FINDOC_WARMUP": "0"})
    assert out.returncode == 0, out.stderr[-800:]
    loaded = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else ""
    assert loaded == "", f"loaded at startup: {loaded}"


def test_nl_sql_engine_is_lazy_and_skips_missing_demo_tables(monkeypatch):
    from app.services.sql_service import FinancialSQLService
    svc = FinancialSQLService()
    assert svc._engine is None                                   # nothing built at import/construct time
    monkeypatch.setattr(svc, "_missing_tables", lambda: ["financial_metrics"])
    assert svc.nl_sql_engine is None and svc._engine_failed_at   # missing tables: feature off, retried later
    assert svc._llamaindex_nl_sql("revenue?") is None


def test_filings_preload_never_runs_in_tests_and_covers_the_catalogue():
    from app.investment import preload
    assert not preload.enabled()                              # FINDOC_CLOUD_IO_DISABLED in tests
    order = preload.order()
    assert order[:3] == ["RELIANCE", "TCS", "HDFCBANK"] and "ADANIGREEN" in order and "JIOPLATFORMS" not in order
    import threading
    stop = threading.Event(); stop.set()
    assert preload.run(stop, delay=0) == {"stopped": True}    # a stopped preload does nothing
