from __future__ import annotations

import logging
import os
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from app.core.settings import settings

logger = logging.getLogger(__name__)
_client = None
_init_attempted = False
_init_lock = threading.Lock()
# Prompts Langfuse does not have (or could not serve) are not re-fetched on every
# request: a missing managed prompt otherwise costs a blocking round trip per call.
_PROMPT_MISSES: dict[str, float] = {}
_PROMPT_MISS_TTL_S = 300.0


from app.services.performance import timed


@timed('telemetry_client')
def get_client():
    """Return a lazily initialized Langfuse v3 client.

    FinDoc must keep answering even when observability is temporarily unavailable,
    so all Langfuse integration is deliberately fail-open.
    """
    global _client, _init_attempted
    if os.getenv("FINDOC_TELEMETRY_DISABLED") == "1":
        return None
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return None
    if _client is not None:
        return _client
    with _init_lock:   # a request arriving during warm-up waits instead of losing telemetry
        if _client is not None:
            return _client
        if _init_attempted:
            return None
        _init_attempted = True
        return _init_client()


_last_error: Optional[str] = None


def _import_langfuse():
    """Import the SDK, retrying a concurrent-import race.

    Python 3.12 (the Docker image) raises KeyError('pydantic.v1') when this warm-up thread imports
    langfuse while the main thread is still importing pydantic.v1 for another library (live,
    2026-11-13). The race clears once the other import finishes, so a short retry succeeds.
    """
    for attempt in range(4):
        try:
            from langfuse import Langfuse
            return Langfuse
        except (KeyError, ImportError):
            if attempt == 3:
                raise
            for name in [m for m in sys.modules if m == "langfuse" or m.startswith("langfuse.")]:
                sys.modules.pop(name, None)     # drop the half-initialised package before retrying
            time.sleep(0.5 * (attempt + 1))


def _init_client():
    global _client, _last_error
    try:
        Langfuse = _import_langfuse()
        _client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_base_url,
            timeout=5,
        )
        _last_error = None
        return _client
    except Exception as exc:
        _last_error = f"{type(exc).__name__}: {exc}"[:200]
        logger.warning("Langfuse unavailable; continuing with local observability: %s", _last_error)
        return None


def status() -> dict:
    """For /api/health and the startup test: configured, initialised, and the last init error."""
    return {"configured": bool(settings.langfuse_public_key and settings.langfuse_secret_key),
            "initialised": _client is not None, "error": _last_error}


def get_prompt(name: str, fallback: str) -> str:
    """Load a production prompt from Langfuse Prompt Management with local fallback."""
    return get_prompt_details(name,fallback)['text']


def _fetch_prompt(client, name: str, fallback: str):
    kwargs = {"label": "production", "type": "text", "fallback": fallback, "cache_ttl_seconds": 60}
    try:
        return client.get_prompt(name, **kwargs, max_retries=0, fetch_timeout_seconds=3)
    except TypeError:   # SDK without these keyword arguments
        return client.get_prompt(name, **kwargs)


def get_prompt_details(name: str, fallback: str) -> dict:
    """Keep actual managed version separate from the local contract version."""
    missed = _PROMPT_MISSES.get(name)
    if missed is not None and time.monotonic() - missed < _PROMPT_MISS_TTL_S:
        return {'text':fallback,'source':'local_fallback','managed_version':None}
    client = get_client()
    if client is not None:
        try:
            prompt = _fetch_prompt(client, name, fallback)
            text=getattr(prompt,'prompt',fallback)
            if not isinstance(text,str) or not text.strip():raise ValueError('Invalid managed prompt')
            local=bool(getattr(prompt,'is_fallback',False))
            if local:
                _PROMPT_MISSES[name] = time.monotonic()
            else:
                _PROMPT_MISSES.pop(name, None)
            return {'text':text,'source':'local_fallback' if local else 'langfuse_production',
                    'managed_version':None if local else getattr(prompt,'version',None)}
        except Exception as exc:
            _PROMPT_MISSES[name] = time.monotonic()
            logger.debug("Prompt %s unavailable from Langfuse: %s", name, type(exc).__name__)
    return {'text':fallback,'source':'local_fallback','managed_version':None}


def warm_up_in_background() -> None:
    """Start the Langfuse client off the request path (it can take 10+ s cold).

    Skipped under pytest and when telemetry is disabled or unconfigured.
    """
    if "pytest" in sys.modules or os.getenv("FINDOC_TELEMETRY_DISABLED") == "1":
        return
    if not (settings.langfuse_public_key and settings.langfuse_secret_key) or _client is not None or _init_attempted:
        return
    try:
        import pydantic.v1  # noqa: F401  load on the calling thread so the warm-up thread cannot race it
    except Exception:
        pass
    threading.Thread(target=get_client, name="langfuse-warm-up", daemon=True).start()


@dataclass
class TraceHandle:
    """Small compatibility wrapper around Langfuse spans.

    It mirrors the Course-3 S9 pattern (start_span -> span.trace_id -> update -> end)
    while providing a local trace id when Langfuse cannot be reached.
    """

    name: str
    span: Any = None
    trace_id: str = ""

    def update(self, *, output: Any = None, metadata: Optional[dict[str, Any]] = None,
               level: Optional[str] = None, status_message: Optional[str] = None) -> None:
        if self.span is None:
            return
        try:
            kwargs: dict[str, Any] = {}
            if output is not None:
                kwargs["output"] = output
            if metadata is not None:
                kwargs["metadata"] = metadata
            if level is not None:
                kwargs["level"] = level
            if status_message is not None:
                kwargs["status_message"] = status_message
            if kwargs:
                self.span.update(**kwargs)
        except Exception as exc:
            logger.debug("Langfuse span update skipped: %s", exc)

    def end(self) -> None:
        if self.span is None:
            return
        try:
            self.span.end()
        except Exception as exc:
            logger.debug("Langfuse span end skipped: %s", exc)


@timed('telemetry_span_start')
def start_trace(name: str, *, input: Any = None, metadata: Optional[dict[str, Any]] = None) -> TraceHandle:
    """Start a Langfuse span and return a trace handle with a stable trace id."""
    fallback_id = uuid.uuid4().hex
    client = get_client()
    if client is None:
        return TraceHandle(name=name, span=None, trace_id=fallback_id)
    try:
        span = (client.start_observation(name=name, as_type="span", input=input, metadata=metadata or {})
                if hasattr(client, "start_observation") else client.start_span(name=name, input=input, metadata=metadata or {}))
        return TraceHandle(name=name, span=span, trace_id=str(getattr(span, "trace_id", fallback_id)))
    except Exception as exc:
        logger.warning("Could not start Langfuse trace; using local trace id: %s", exc)
        return TraceHandle(name=name, span=None, trace_id=fallback_id)


def score_trace(trace_id: str, name: str, value: float, comment: Optional[str] = None) -> None:
    """Attach a numeric quality score to a Langfuse trace when available."""
    client = get_client()
    if client is None:
        return
    try:
        # Course 3 S9 uses create_score with NUMERIC scores. Keep a compatibility
        # fallback for SDK minor-version differences.
        if hasattr(client, "create_score"):
            kwargs: dict[str, Any] = {
                "trace_id": trace_id,
                "name": name,
                "value": float(max(0.0, min(1.0, value))),
                "data_type": "NUMERIC",
            }
            if comment:
                kwargs["comment"] = comment
            client.create_score(**kwargs)
        elif hasattr(client, "score"):
            client.score(trace_id=trace_id, name=name, value=float(value), comment=comment)
    except Exception as exc:
        logger.debug("Langfuse score skipped: %s", exc)


def sync_dataset(name: str, description: str, items: list[dict[str, Any]], metadata: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Create/populate a Langfuse evaluation dataset using the S9 course pattern.

    Re-running may create duplicate items depending on the Langfuse project/version,
    so this function is intended for explicit evaluation setup rather than app startup.
    """
    client = get_client()
    if client is None:
        return {"synced": False, "reason": "Langfuse unavailable", "items": 0}
    try:
        try:
            client.create_dataset(name=name, description=description, metadata=metadata or {})
        except Exception as exc:
            # Existing dataset is a valid state.
            logger.info("Langfuse dataset create returned: %s", exc)
        count = 0
        for item in items:
            question = item.get("input") or item.get("question")
            stable_key = str(item.get("id") or question or count)
            stable_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"langfuse:{name}:{stable_key}"))
            client.create_dataset_item(
                id=stable_id,
                dataset_name=name,
                input=question if isinstance(question, dict) else {"question": question},
                expected_output=item.get("expected_output") or item.get("expected") or item.get("route"),
                metadata=item.get("metadata") or {
                    k: v for k, v in item.items()
                    if k not in {"id", "input", "question", "expected", "expected_output"}
                },
            )
            count += 1
        client.flush()
        return {"synced": True, "dataset": name, "items": count}
    except Exception as exc:
        logger.warning("Langfuse dataset sync failed: %s", exc)
        return {"synced": False, "reason": str(exc), "items": 0}


def flush() -> None:
    client = get_client()
    if client is not None:
        try:
            client.flush()
        except Exception:
            pass
