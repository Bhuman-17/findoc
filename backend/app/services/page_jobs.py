"""Background jobs for the Compare companies and Portfolio check-up pages.

A page starts a job and polls it: the job reports which agent is working right now ("Fetching live prices…"),
fills its result cards one by one as each agent finishes, and can be stopped. Jobs live in memory on the one
API instance (512 MB plan: at most 2 run at once, each owner sees only their own, finished jobs expire after
15 minutes). A failed card carries its own plain reason; the rest of the page still fills.
"""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from app.agents.registry import label

MAX_JOBS = 60
KEEP_S = 15 * 60
_POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="page-job")   # waiting jobs hold a queue ticket, not CPU
_JOBS: dict[str, "Job"] = {}
_LOCK = threading.Lock()


class Stopped(Exception):
    pass


class Job:
    def __init__(self, kind: str, owner: str):
        self.id = f"PJ-{uuid.uuid4().hex[:16].upper()}"
        self.kind, self.owner = kind, owner
        self.status = "queued"
        self.started = time.time()
        self.finished: float | None = None
        self.steps: list[dict[str, Any]] = []
        self.sections: dict[str, Any] = {}
        self.errors: dict[str, str] = {}
        self.agents: list[str] = []
        self.history_id: str | None = None
        self.stop_requested = False
        self._lock = threading.Lock()

    # Called by the page's builder -------------------------------------------------------------
    def step(self, agent: str, text: str) -> None:
        """A live status line from the agent that is working now; the previous running step of that agent ends."""
        self.check()
        with self._lock:
            for s in self.steps:
                if s["agent"] == agent and s["state"] == "running":
                    s["state"], s["ended"] = "done", time.time()
            self.steps.append({"agent": agent, "agent_name": label(agent), "text": text, "state": "running",
                               "started": time.time(), "ended": None})
            if agent not in self.agents:
                self.agents.append(agent)

    def put(self, section: str, value: Any, *, agent: str | None = None) -> None:
        """One result card is ready; it appears on the page at the next poll."""
        with self._lock:
            self.sections[section] = value
            if agent:
                for s in self.steps:
                    if s["agent"] == agent and s["state"] == "running":
                        s["state"], s["ended"] = "done", time.time()

    def fail(self, section: str, reason: str, *, agent: str | None = None) -> None:
        with self._lock:
            self.errors[section] = reason
            for s in self.steps:
                if (agent is None or s["agent"] == agent) and s["state"] == "running":
                    s["state"], s["ended"] = ("failed" if agent else s["state"]), time.time()

    def check(self) -> None:
        if self.stop_requested:
            raise Stopped()

    # Read by the API ----------------------------------------------------------------------------
    def public(self) -> dict[str, Any]:
        with self._lock:
            now = time.time()
            current = next((s for s in reversed(self.steps) if s["state"] == "running"), None)
            queue = None
            if self.status == "queued":
                from app.services import heavy_queue
                queue = heavy_queue.position(self.id)
            return {"job_id": self.id, "kind": self.kind, "status": self.status, "queue": queue,
                    "elapsed_s": round((self.finished or now) - self.started, 1),
                    "current": current["text"] if current and self.status == "running" else None,
                    "steps": [dict(s) for s in self.steps], "sections": dict(self.sections), "errors": dict(self.errors),
                    "agents": [{"id": a, "name": label(a)} for a in self.agents], "history_id": self.history_id}


def _prune() -> None:
    now = time.time()
    with _LOCK:
        for jid in [j for j, job in _JOBS.items() if job.finished and now - job.finished > KEEP_S]:
            _JOBS.pop(jid, None)
        while len(_JOBS) > MAX_JOBS:
            _JOBS.pop(next(iter(_JOBS)))


def start(kind: str, owner: str, build: Callable[[Job], None], on_done: Callable[[Job], None] | None = None) -> dict[str, Any]:
    """on_done(job) runs after a successful build, before the page sees "completed" (history saving)."""
    _prune()
    job = Job(kind, owner)
    with _LOCK:
        _JOBS[job.id] = job

    def run() -> None:
        from app.services import heavy_queue
        try:
            with heavy_queue.slot(job.kind, owner, job.id, should_stop=lambda: job.stop_requested) as ok:
                if not ok:
                    raise Stopped()
                job.status = "running"
                job.started = time.time()
                build(job)
            if on_done:
                try:
                    on_done(job)
                except Exception:                          # history is a convenience: the result still shows
                    import logging
                    logging.getLogger(__name__).exception("Page job %s: saving history failed", job.id)
            job.status = "completed"
        except Stopped:
            job.status = "stopped"
        except Exception as exc:                           # a bug must not leave the page spinning
            import logging
            logging.getLogger(__name__).exception("Page job %s failed", job.id)
            job.errors["_job"] = f"Something went wrong while building this page ({type(exc).__name__}). Press Retry."
            job.status = "failed"
        finally:
            with job._lock:
                for s in job.steps:
                    if s["state"] == "running":
                        s["state"], s["ended"] = ("done" if job.status == "completed" else "stopped"), time.time()
            job.finished = time.time()

    from contextvars import copy_context
    ctx = copy_context()                                   # keeps the caller's database scope (row security)
    _POOL.submit(ctx.run, run)
    return job.public()


def get(job_id: str, owner: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
    return job.public() if job and job.owner == owner else None


def stop(job_id: str, owner: str) -> dict[str, Any] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
    if not job or job.owner != owner:
        return None
    job.stop_requested = True
    return job.public()


def run_inline(kind: str, owner: str, build: Callable[[Job], None]) -> dict[str, Any]:
    """Synchronous run (tests and evaluation scripts)."""
    job = Job(kind, owner)
    job.status = "running"
    build(job)
    job.status, job.finished = "completed", time.time()
    return job.public()
