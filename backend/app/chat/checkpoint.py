"""Conversation memory as a persistent LangGraph CHECKPOINT plus a windowed CONVERSATION BUFFER (v1.1, mentor M-01).

Design, in the mentor's words:
  * Checkpoint  - a LangGraph `BaseCheckpointSaver` that stores every memory step in PostgreSQL table
                  `findoc_chat_checkpoints` (owner_sub, conversation_uid, checkpoint json, step, created_at), with
                  thread_id = conversation id. Forced row-level security: a user can only read and write their own
                  threads. Survives logout/login, another device, a server restart and a second Render instance.
  * Buffer      - the checkpointed state keeps the last N = 6 turns verbatim (question + short answer) and folds older
                  turns into a rolling summary. It is loaded on every turn of that conversation.
  * Offer       - when an answer ends with an offer ("Would you like me to calculate ...?"), the offer is saved in
                  the checkpoint; a short "yes / ok / sure / go ahead / do it" on the next turn executes it (B-18).

Why not a pure in-memory checkpoint (LangGraph MemorySaver): it lives in one Python process, so it is lost on logout
+ login when the next request reaches another worker, on every deploy/restart, and it is not shared across instances.
In-memory is used only as a per-process read cache of the latest state (`_CACHE`), never as the source of truth.

Safe-off: when the table does not exist yet (owner SQL not run), nothing is written and `load` rebuilds the same buffer
from the conversation's stored messages, so behaviour is unchanged. Memory never blocks an answer.
"""
from __future__ import annotations

import base64
import re
import threading
import time
from collections import OrderedDict
from typing import Any, Optional, TypedDict

from app.db.session import SessionLocal

BUFFER_TURNS = 6            # windowed buffer: last N turns kept verbatim
SUMMARY_CHARS = 900         # rolling summary of older turns (deterministic, no model call)
KEEP_CHECKPOINTS = 12       # rolling history kept per conversation thread
TABLE = "findoc_chat_checkpoints"

_CACHE: "OrderedDict[tuple[str, str], tuple[float, dict]]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_STATS = {"writes": 0, "failures": 0, "last_error": None, "last_write_at": None, "last_bytes": 0}


class MemoryState(TypedDict, total=False):
    turn: dict              # input: {"user": str, "assistant": str, "route": str, "subject": str}
    buffer: list            # last BUFFER_TURNS turns
    summary: str            # rolling summary of older turns
    pending_offer: str      # an offer the last answer made, executed by a short "yes"
    subject: str            # what the conversation is about (first substantive question / follow-up subject)
    turns: int


# ---- offers (B-18) ---------------------------------------------------------------------------------------------

_OFFER = re.compile(
    r"(?:^|[.!?\n]\s*)((?:would you like(?: me)? to|do you want(?: me)? to|shall i|should i|want me to|"
    r"i can (?:also )?(?:calculate|compute|work out|show|run|build|make|compare|chart|plot|prepare|walk you through|give you)|"
    r"if you(?:'d| would)? like,? i can|let me know if you(?:'d| would)? like(?: me)? to)\s[^?\n]{3,240}[?.]?)\s*$",
    re.I)
_YES = re.compile(r"^\s*(?:yes|yeah|yep|yup|ok(?:ay)?|sure|go ahead|do it|please do|yes please|sounds good|let'?s do it|"
                  r"haan|ha|ji|ok go ahead|yes go ahead|please|go on|continue)[,\s]*(?:please|thanks|thank you)?[.!]*\s*$", re.I)


def offer_in(answer: str) -> str:
    """The offer an answer ends with, as an instruction ('Calculate XIRR for ...'), or ''."""
    text = (answer or "").strip()
    tail = text[-600:]
    m = _OFFER.search(tail)
    if not m:
        return ""
    offer = m.group(1).strip().rstrip("?.! ")
    offer = re.sub(r"^(?:would you like(?: me)? to|do you want(?: me)? to|shall i|should i|want me to|"
                   r"if you(?:'d| would)? like,? i can|let me know if you(?:'d| would)? like(?: me)? to|i can (?:also )?)\s*",
                   "", offer, flags=re.I)
    offer = re.sub(r"\s*(?:for you|if you (?:like|want|wish))$", "", offer, flags=re.I)
    return (offer[:1].upper() + offer[1:])[:240] if offer else ""


def is_acceptance(message: str) -> bool:
    return bool(_YES.match(message or ""))


def accepted_offer(message: str, memory: Optional[dict]) -> Optional[str]:
    """A short 'yes' after an offer becomes that offer as the user's request (with the topic), else None."""
    if not is_acceptance(message):
        return None
    offer = (memory or {}).get("pending_offer") or ""
    if not offer:
        return None
    subject = (memory or {}).get("subject") or ""
    return f"Yes, please go ahead: {offer}." + (f"\n(Context: {subject[:300]})" if subject else "")


# ---- the memory graph ------------------------------------------------------------------------------------------

def _gist(text: str, limit: int = 160) -> str:
    one = re.sub(r"\s+", " ", re.sub(r"[#*_`>|]", " ", text or "")).strip()
    first = re.split(r"(?<=[.!?])\s", one, maxsplit=1)[0]
    return (first[: limit - 1] + "…") if len(first) > limit else first


def remember(state: MemoryState) -> MemoryState:
    """One memory step: append the turn, keep the last N verbatim, fold older ones into the summary."""
    turn = dict(state.get("turn") or {})
    buffer = list(state.get("buffer") or [])
    buffer.append({"user": (turn.get("user") or "")[:600], "assistant": _gist(turn.get("assistant") or "", 400),
                   "route": turn.get("route") or ""})
    summary = state.get("summary") or ""
    while len(buffer) > BUFFER_TURNS:
        old = buffer.pop(0)
        piece = f"Q: {_gist(old['user'], 120)} → {_gist(old['assistant'], 140)}"
        summary = (summary + " | " + piece) if summary else "Earlier: " + piece
        if len(summary) > SUMMARY_CHARS:
            summary = "Earlier: …" + summary[-(SUMMARY_CHARS - 10):]
    subject = turn.get("subject") or state.get("subject") or ""
    if not subject and turn.get("user") and not is_acceptance(turn["user"]):
        subject = turn["user"][:300]
    return {"buffer": buffer, "summary": summary, "pending_offer": offer_in(turn.get("assistant") or ""),
            "subject": subject, "turns": int(state.get("turns") or 0) + 1}


_GRAPH = None


def memory_graph():
    """START -> remember -> END, compiled without a saver; the owner-scoped saver is bound per call."""
    global _GRAPH
    if _GRAPH is None:
        from langgraph.graph import END, START, StateGraph
        g = StateGraph(MemoryState)
        g.add_node("remember", remember)
        g.add_edge(START, "remember")
        g.add_edge("remember", END)
        _GRAPH = g
    return _GRAPH


# ---- the PostgreSQL checkpointer -------------------------------------------------------------------------------

def _saver_class():
    from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple

    class PostgresChatSaver(BaseCheckpointSaver):
        """Owner-scoped LangGraph saver over findoc_chat_checkpoints (thread_id = conversation_uid)."""

        def __init__(self, owner: str, conversation_uid: str, sessions=None):
            super().__init__()
            self.owner, self.thread = owner, conversation_uid
            self._sessions = sessions
            self._writes: dict[str, list] = {}

        def _session(self):
            return (self._sessions or SessionLocal)()

        def _check(self, config):
            if (config.get("configurable") or {}).get("thread_id") != self.thread:
                raise PermissionError("Checkpoint thread mismatch")

        def _enc(self, value):
            kind, raw = self.serde.dumps_typed(value)
            return {"type": kind, "data": base64.b64encode(raw).decode("ascii")}

        def _dec(self, value):
            return self.serde.loads_typed((value["type"], base64.b64decode(value["data"])))

        def _cfg(self, cid):
            return {"configurable": {"thread_id": self.thread, "checkpoint_ns": "", "checkpoint_id": cid}}

        def _query(self):
            from sqlalchemy import select
            from app.db.models import ChatCheckpoint
            return select(ChatCheckpoint).where(ChatCheckpoint.owner_sub == self.owner,
                                                ChatCheckpoint.conversation_uid == self.thread)

        def get_tuple(self, config):
            from app.db.models import ChatCheckpoint
            self._check(config)
            with self._session() as db:
                q = self._query()
                cid = (config.get("configurable") or {}).get("checkpoint_id")
                if cid:
                    q = q.where(ChatCheckpoint.checkpoint_id == cid)
                row = db.scalar(q.order_by(ChatCheckpoint.id.desc()).limit(1))
                if row is None:
                    return None
                return CheckpointTuple(config=self._cfg(row.checkpoint_id), checkpoint=self._dec(row.checkpoint),
                                       metadata=self._dec(row.meta),
                                       parent_config=self._cfg(row.parent_id) if row.parent_id else None,
                                       pending_writes=self._writes.get(row.checkpoint_id, []))

        def list(self, config, *, filter=None, before=None, limit=None):
            from app.db.models import ChatCheckpoint
            with self._session() as db:
                q = self._query().order_by(ChatCheckpoint.id.desc()).limit(limit or KEEP_CHECKPOINTS)
                ids = [r.checkpoint_id for r in db.scalars(q)]
            for cid in ids:
                found = self.get_tuple(self._cfg(cid))
                if found:
                    yield found

        def put(self, config, checkpoint, metadata, new_versions):
            from app.db.models import ChatCheckpoint
            self._check(config)
            encoded, meta = self._enc(checkpoint), self._enc(metadata)
            size = len(encoded["data"]) + len(meta["data"])
            with self._session() as db:
                db.add(ChatCheckpoint(owner_sub=self.owner, conversation_uid=self.thread, checkpoint_id=checkpoint["id"],
                                      parent_id=(config.get("configurable") or {}).get("checkpoint_id"),
                                      step=int((metadata or {}).get("step") or 0), checkpoint=encoded, meta=meta,
                                      size_bytes=size))
                db.flush()
                stale = list(db.scalars(self._query().order_by(ChatCheckpoint.id.desc()).offset(KEEP_CHECKPOINTS)))
                for row in stale:                       # rolling window of this thread's own checkpoints
                    db.delete(row)
                db.commit()
            _STATS.update(last_bytes=size)
            return self._cfg(checkpoint["id"])

        def put_writes(self, config, writes, task_id, task_path=""):
            cid = (config.get("configurable") or {}).get("checkpoint_id")
            self._writes.setdefault(cid, []).extend((task_id, ch, v) for ch, v in writes)

    return PostgresChatSaver


_AVAILABLE: dict[int, bool] = {}
_MISSED: dict[int, float] = {}


def available(sessions=None) -> bool:
    """True once the table exists (cached per session factory; a missing table is re-checked every call)."""
    factory = sessions or SessionLocal
    if _AVAILABLE.get(id(factory)):
        return True
    missed = _MISSED.get(id(factory))
    if missed and time.monotonic() - missed < 60:
        return False                    # re-check a missing table at most once a minute (owner SQL may land live)
    try:
        from sqlalchemy import inspect
        with factory() as db:
            ok = inspect(db.get_bind()).has_table(TABLE)
    except Exception:
        ok = False
    if ok:
        _AVAILABLE[id(factory)] = True
        _MISSED.pop(id(factory), None)
    else:
        _MISSED[id(factory)] = time.monotonic()
    return ok


def _config(conversation_uid: str) -> dict:
    return {"configurable": {"thread_id": conversation_uid, "checkpoint_ns": ""}, "run_name": "findoc-chat-memory"}


def record_turn(owner: str, conversation_uid: str, user: str, assistant: str, *, route: str = "", subject: str = "",
                sessions=None) -> dict:
    """Run one memory step and checkpoint it. Returns {'saved': bool, ...}; never raises."""
    if not (owner and conversation_uid):
        return {"saved": False, "reason": "no owner"}
    try:
        if not available(sessions):
            return {"saved": False, "reason": "table missing"}
        started = time.perf_counter()
        graph = memory_graph().compile(checkpointer=_saver_class()(owner, conversation_uid, sessions))
        out = graph.invoke({"turn": {"user": user or "", "assistant": assistant or "", "route": route or "",
                                     "subject": subject or ""}}, _config(conversation_uid))
        values = {k: out.get(k) for k in ("buffer", "summary", "pending_offer", "subject", "turns")}
        with _CACHE_LOCK:
            _CACHE[(owner, conversation_uid)] = (time.time(), values)
            while len(_CACHE) > 256:
                _CACHE.popitem(last=False)
        _STATS.update(writes=_STATS["writes"] + 1, last_write_at=time.time())
        return {"saved": True, "turns": values.get("turns"), "ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception as exc:        # memory never blocks an answer
        _STATS.update(failures=_STATS["failures"] + 1, last_error=type(exc).__name__)
        return {"saved": False, "reason": type(exc).__name__}


def load(owner: str, conversation_uid: Optional[str], messages: Optional[list] = None, *, sessions=None) -> dict:
    """The conversation's memory for this turn: the checkpoint when present, else rebuilt from stored messages.
    Adds 'source': 'checkpoint' | 'messages' | 'none'."""
    if not (owner and conversation_uid):
        return {"source": "none"}
    try:
        if available(sessions):
            graph = memory_graph().compile(checkpointer=_saver_class()(owner, conversation_uid, sessions))
            snap = graph.get_state(_config(conversation_uid))
            values = dict(snap.values or {}) if snap else {}
            last = next((str(m.get("content") or "") for m in reversed(messages or []) if m.get("role") == "assistant"), None)
            fresh = last is None or (values.get("buffer") and values["buffer"][-1].get("assistant") == _gist(last, 400))
            if values.get("turns") and fresh:
                values.pop("turn", None)
                return {**values, "source": "checkpoint", "step": (snap.metadata or {}).get("step")}
            # A checkpoint older than the latest stored answer (its write failed) is never used: a "yes" must not
            # execute a superseded offer (Codex review #5). The stored messages are the fallback truth.
    except Exception as exc:
        _STATS.update(failures=_STATS["failures"] + 1, last_error=type(exc).__name__)
    return {**rebuild(messages or []), "source": "messages" if messages else "none"}


def rebuild(messages: list) -> dict:
    """Same buffer/summary/offer from the stored message list (safe-off path; also the migration path)."""
    state: dict = {}
    question = ""
    for row in messages or []:
        if row.get("role") == "user":
            question = str(row.get("content") or "")
        elif row.get("role") == "assistant":
            audit = ((row.get("payload") or {}).get("audit") or {}) if isinstance(row.get("payload"), dict) else {}
            subject = (audit.get("conversation_context") or {}).get("subject") or ""
            state = {**state, **remember({**state, "turn": {"user": question, "assistant": str(row.get("content") or ""),
                                                              "route": row.get("route") or "", "subject": subject}})}
    return state


def stats() -> dict:
    """Process-level checkpoint health for Admin (no conversation content)."""
    return {"table": TABLE, "available": available(), **{k: v for k, v in _STATS.items()},
            "buffer_turns": BUFFER_TURNS, "summary_chars": SUMMARY_CHARS, "keep_checkpoints": KEEP_CHECKPOINTS}
