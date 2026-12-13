"""Startup warm-up so the first question after a restart is not the slow one.

Live eval 2026-11-12: the first question of a run ("Hii") took 6.8-14.3 s while the next
ones took 3-4 s: the first request paid for building the LangGraph graphs and opening the
HTTPS connection to Azure OpenAI. This runs once in a background thread at startup and:
  1. builds the front-door and research graphs;
  2. opens the HTTPS connection through the SAME pooled HTTP clients the model calls use
     (LangChain's Azure client and llm_service's client) with a plain GET to the endpoint
     root. No completion is requested, so nothing is billed; any HTTP status is fine.
It never raises, never logs credentials or response bodies, and is skipped when cloud I/O
is disabled (default tests), testing is configured, or either FINDOC_WARMUP=0 or
WARMUP_ON_STARTUP=0. Database, shared-document BM25 and free market prices are
warmed independently; /api/live exposes sanitized per-part status.
"""
from __future__ import annotations

import logging
import os
import time
from threading import Lock
_CONNECT_LOCK=Lock()
_CONNECT_LAST=None

logger = logging.getLogger(__name__)


def enabled() -> bool:
    from app.core.settings import settings
    return (settings.app_env.lower() not in {"test", "testing"}
            and (settings.app_env.lower() == "production" or os.environ.get("FINDOC_WARMUP", "0").lower() in {"1", "true"})
            and not getattr(settings, "testing", False)
            and os.environ.get("WARMUP_ON_STARTUP", "1").lower() not in {"0", "false"}
            and os.environ.get("FINDOC_CLOUD_IO_DISABLED", "").lower() not in {"1", "true"}
            and os.environ.get("FINDOC_WARMUP", "1").lower() not in {"0", "false"})


def _touch(http_client, url: str) -> bool:
    """One non-generation GET through a pooled httpx client (TLS handshake + keep-alive)."""
    if http_client is None or not url:
        return False
    try:
        http_client.get(url, timeout=10)
        return True
    except Exception:
        return False


def _warm_connections() -> dict:
    """Returns timings in ms (for the log); safe to call more than once."""
    started = time.perf_counter()
    out: dict = {}
    try:
        from app.chat.graph import front_door_graph, research_graph
        front_door_graph()
        research_graph()
        out["graphs_ms"] = round((time.perf_counter() - started) * 1000)
    except Exception as exc:
        out["graphs"] = type(exc).__name__
    global _CONNECT_LAST
    try:
        from app.chat import models
        from app.core.settings import settings
        from app.services.llm_service import llm_service
        with _CONNECT_LOCK:
            now=time.monotonic()
            if models.available() and (_CONNECT_LAST is None or now-_CONNECT_LAST>=300):
                _CONNECT_LAST=now
                # One free TLS/root GET only; never a chat or embedding request.
                out['connection']=_touch(getattr(llm_service.client,'_client',None),settings.model_endpoint.rstrip('/')+'/')
            else:out['connection']='cached_or_unconfigured'
    except Exception as exc:
        out['connect']=type(exc).__name__
    out["total_ms"] = round((time.perf_counter() - started) * 1000)
    logger.info("FinDoc model warm-up finished: %s", out)
    return out


_STATUS = {"done": False, "duration_ms": 0, "parts": {}}


def status() -> dict:
    from copy import deepcopy
    return deepcopy(_STATUS)


def _database():
    from sqlalchemy import text
    from app.db.session import engine
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def _local_models():
    # This installation configures Azure embeddings and optional LLM reranking,
    # not local models. Construct transports only; never request paid inference.
    return {"skipped": "No local embedding or reranker configured"}


def _retrieval():
    from app.services.retrieval import FusionRetriever
    from app.services.retrieval.fusion import _BM25_CACHE
    from app.core.settings import settings
    from app.db.scope import database_scope
    cap = max(0, settings.warmup_retrieval_max_chunks)
    if not cap or not isinstance(_BM25_CACHE, dict):
        return {"skipped": "No reusable lexical cache or warm-up disabled"}
    try:
        from llama_index.retrievers.bm25 import BM25Retriever  # noqa: F401
    except ImportError:
        return {"skipped": "Reusable BM25 implementation unavailable"}
    with database_scope("demo-public"):
        retriever = FusionRetriever()
        nodes = retriever._nodes(owner_sub="demo-public", limit=cap)
        retriever._bm25("financial statements", nodes, 1)
    return {"shared_chunks": len(nodes)}


def _markets():
    from app.services import markets_today
    # Free public prices only; startup must not initiate paid news research.
    return markets_today._part("prices", wait=True)[0] is not None


def warm_up() -> dict:
    if not enabled():
        return {"done": False, "disabled": True, "parts": {}}
    from app.core.settings import settings
    time.sleep(max(0, settings.warmup_delay_s))
    started = time.perf_counter()
    _STATUS.update(done=False, parts={})
    for name, function in (("models", _local_models), ("database", _database),
                           ("retrieval", _retrieval), ("markets", _markets),
                           ("connections", _warm_connections)):
        part_started = time.perf_counter()
        part = {"done": False, "error": None}
        try:
            value = function()
            part["done"] = True
            if isinstance(value, dict):
                part["details"] = value
        except Exception as exc:
            part["error"] = type(exc).__name__
            logger.warning("Startup warm-up %s failed (%s)", name, type(exc).__name__)
        part["duration_ms"] = round((time.perf_counter() - part_started) * 1000)
        _STATUS["parts"][name] = part
    _STATUS.update(done=True, duration_ms=round((time.perf_counter() - started) * 1000))
    return status()
