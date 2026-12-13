"""One heavy job at a time (512 MB plan): report reading, Investment Board, Compare companies, Portfolio check-up.

Quick work (chat, prices, Markets today) never comes here. Each heavy job takes a ticket and waits, first come
first served, until a slot is free (MAX_HEAVY_JOBS, default 1). While it waits, the page shows "You're 2nd in
line, about N min" from `position()`; Cancel removes the ticket. The queue itself is in memory on the one API
instance; the jobs it guards are durable rows (ingestion jobs, Board runs) or short page jobs, so after a restart
an interrupted job becomes retryable (stale check / recovery) and never stays stuck "in line".
"""
from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Optional

# Typical run time per kind (seconds), refined with a rolling average of finished jobs.
DEFAULT_SECONDS = {"report": 150.0, "board": 60.0, "compare": 25.0, "portfolio": 15.0}
LABELS = {"report": "reading a report", "board": "an Investment Board run", "compare": "a company comparison",
          "portfolio": "a portfolio check-up"}


@dataclass
class Ticket:
    kind: str
    owner: str
    ref: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    enqueued: float = field(default_factory=time.time)
    started: Optional[float] = None
    cancelled: bool = False


_LOCK = threading.Condition()
_WAITING: deque[Ticket] = deque()
_RUNNING: list[Ticket] = []
_BY_REF: dict[str, Ticket] = {}
_AVG: dict[str, float] = dict(DEFAULT_SECONDS)


def limit() -> int:
    from app.core.settings import settings
    return max(1, int(getattr(settings, "max_heavy_jobs", 1) or 1))


def enter(kind: str, owner: str, ref: str) -> Ticket:
    t = Ticket(kind, owner, ref)
    with _LOCK:
        _WAITING.append(t)
        _BY_REF[ref] = t
        _LOCK.notify_all()
    return t


def acquire(t: Ticket, *, on_wait: Optional[Callable[[dict], None]] = None, should_stop: Optional[Callable[[], bool]] = None,
            poll_s: float = 2.0) -> bool:
    """Block until this ticket is first in line and a slot is free. False when cancelled while waiting."""
    last_report = 0.0
    while True:
        with _LOCK:
            if t.cancelled:
                _drop(t)
                return False
            if _WAITING and _WAITING[0] is t and len(_RUNNING) < limit():
                _WAITING.popleft()
                t.started = time.time()
                _RUNNING.append(t)
                return True
            _LOCK.wait(timeout=poll_s)
        if should_stop and should_stop():
            cancel_ticket(t)
            continue
        if on_wait and time.time() - last_report >= 4:
            last_report = time.time()
            try:
                on_wait(position(t.ref) or {})
            except Exception:
                pass


def release(t: Ticket) -> None:
    with _LOCK:
        if t in _RUNNING:
            _RUNNING.remove(t)
            if t.started:
                took = time.time() - t.started
                _AVG[t.kind] = round(0.7 * _AVG.get(t.kind, took) + 0.3 * took, 1)
        _drop(t)
        _LOCK.notify_all()


def _drop(t: Ticket) -> None:
    try:
        _WAITING.remove(t)
    except ValueError:
        pass
    if _BY_REF.get(t.ref) is t and t not in _RUNNING:
        _BY_REF.pop(t.ref, None)


def cancel_ticket(t: Ticket) -> None:
    with _LOCK:
        t.cancelled = True
        _LOCK.notify_all()


def cancel(ref: str, owner: str) -> bool:
    """Cancel a waiting job (its owner only). A running job is stopped by its own Stop."""
    with _LOCK:
        t = _BY_REF.get(ref)
        if not t or t.owner != owner or t not in _WAITING:
            return False
        t.cancelled = True
        _LOCK.notify_all()
        return True


def position(ref: str) -> Optional[dict]:
    """{'position': 2, 'ahead': 1, 'eta_s': 95, 'text': "You're 2nd in line, about 2 min"} while waiting; None otherwise."""
    with _LOCK:
        t = _BY_REF.get(ref)
        if not t or t not in _WAITING:
            return None
        ahead_waiting = list(_WAITING)[:list(_WAITING).index(t)]
        now = time.time()
        eta = sum(max(10.0, _AVG.get(r.kind, 60.0) - (now - (r.started or now))) for r in _RUNNING)
        eta += sum(_AVG.get(w.kind, 60.0) for w in ahead_waiting)
        if len(_RUNNING) < limit() and not ahead_waiting:
            eta = 0.0
        pos = len(ahead_waiting) + len(_RUNNING) + 1
        busy = (_RUNNING[0].kind if _RUNNING else (ahead_waiting[0].kind if ahead_waiting else None))
    minutes = max(1, round(eta / 60)) if eta > 0 else 0
    return {"position": pos, "ahead": pos - 1, "eta_s": round(eta), "busy_with": LABELS.get(busy or "", ""),
            "text": (f"You're {_ordinal(pos)} in line, about {minutes} min." if pos > 1 else "Starting now…")}


def snapshot() -> dict:
    with _LOCK:
        return {"running": [(t.kind, round(time.time() - (t.started or time.time()))) for t in _RUNNING],
                "waiting": [t.kind for t in _WAITING], "limit": limit(), "avg_s": dict(_AVG)}


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


class slot:
    """`with slot(kind, owner, ref, ...) as ok:` – waits its turn; ok is False when cancelled while waiting."""
    def __init__(self, kind: str, owner: str, ref: str, **kw):
        self.t = enter(kind, owner, ref)
        self.kw = kw
        self.ok = False

    def __enter__(self) -> bool:
        self.ok = acquire(self.t, **self.kw)
        return self.ok

    def __exit__(self, *exc) -> None:
        release(self.t)
