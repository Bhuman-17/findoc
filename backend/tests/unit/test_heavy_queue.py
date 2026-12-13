"""MASTER RUN 3, task 1: one heavy job at a time (report reading, Board, Compare, Portfolio); quick work never queued."""
from __future__ import annotations

import threading
import time

import pytest

from app.services import heavy_queue as hq
from app.services import page_jobs


@pytest.fixture(autouse=True)
def clean_queue(monkeypatch):
    monkeypatch.setattr(hq, "_WAITING", hq.deque())
    monkeypatch.setattr(hq, "_RUNNING", [])
    monkeypatch.setattr(hq, "_BY_REF", {})
    monkeypatch.setattr(hq, "_AVG", dict(hq.DEFAULT_SECONDS))
    monkeypatch.setattr(hq, "limit", lambda: 1)


def test_second_job_waits_with_its_place_and_eta_then_runs():
    first = hq.enter("board", "alice", "run-1")
    assert hq.acquire(first)
    second = hq.enter("portfolio", "bob", "pj-2")
    pos = hq.position("pj-2")
    assert pos["position"] == 2 and pos["ahead"] == 1 and pos["text"].startswith("You're 2nd in line, about ")
    assert pos["busy_with"] == "an Investment Board run"
    got = {}
    t = threading.Thread(target=lambda: got.setdefault("ok", hq.acquire(second, poll_s=0.05)))
    t.start()
    time.sleep(0.2)
    assert "ok" not in got                       # still waiting while the Board run holds the slot
    hq.release(first)
    t.join(2)
    assert got["ok"] is True and hq.position("pj-2") is None
    hq.release(second)
    assert hq.snapshot()["running"] == [] and hq.snapshot()["waiting"] == []


def test_cancel_while_waiting_is_owner_only():
    hq.acquire(hq.enter("report", "alice", "ING-1"))
    waiting = hq.enter("compare", "bob", "pj-9")
    assert hq.cancel("pj-9", "mallory") is False
    assert hq.cancel("pj-9", "bob") is True
    assert hq.acquire(waiting, poll_s=0.05) is False
    assert hq.position("pj-9") is None


def test_two_users_board_and_portfolio_at_once_the_second_waits_then_finishes():
    """The task's own test, at page-job level: two heavy jobs from two users start together; one runs, the other
    shows "You're 2nd in line…", then completes."""
    gate = threading.Event()

    def slow(job):
        job.step("market", "working…")
        gate.wait(3)
        job.put("done", True)

    def quick(job):
        job.put("done", True)
    a = page_jobs.start("portfolio", "alice", slow)
    time.sleep(0.2)
    b = page_jobs.start("compare", "bob", quick)
    deadline = time.time() + 3
    seen = None
    while time.time() < deadline:
        seen = page_jobs.get(b["job_id"], "bob")
        if seen["status"] == "queued" and seen["queue"]:
            break
        time.sleep(0.05)
    assert seen["status"] == "queued" and seen["queue"]["position"] == 2
    assert page_jobs.get(a["job_id"], "alice")["status"] == "running"
    gate.set()
    deadline = time.time() + 5
    while time.time() < deadline and page_jobs.get(b["job_id"], "bob")["status"] != "completed":
        time.sleep(0.05)
    assert page_jobs.get(a["job_id"], "alice")["status"] == "completed"
    assert page_jobs.get(b["job_id"], "bob")["status"] == "completed"


def test_stopping_a_waiting_page_job_cancels_it():
    gate = threading.Event()
    a = page_jobs.start("portfolio", "alice", lambda job: gate.wait(3))
    time.sleep(0.2)
    b = page_jobs.start("compare", "bob", lambda job: None)
    time.sleep(0.2)
    page_jobs.stop(b["job_id"], "bob")
    deadline = time.time() + 5
    while time.time() < deadline and page_jobs.get(b["job_id"], "bob")["status"] not in ("stopped",):
        time.sleep(0.05)
    assert page_jobs.get(b["job_id"], "bob")["status"] == "stopped"
    gate.set()


def test_quick_work_is_never_queued():
    """Chat, prices and Markets today do not import the heavy queue."""
    import inspect
    from app.chat import quotes
    from app.services import markets_today
    for module in (quotes, markets_today):
        assert "heavy_queue" not in inspect.getsource(module)
