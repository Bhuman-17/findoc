"""LangChain chat model for routing and planning.

Uses the same selected provider, model and credentials as the rest of FinDoc
(GPT-5.4-mini by default); only the client library differs (langchain-openai).
Token usage is added to the request's usage tracker so cost reporting stays
complete, and Langfuse's LangChain callback traces each call when available.
Tests inject a fake model with set_model_factory(); no paid call is made.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from app.core.settings import settings

logger = logging.getLogger(__name__)
_FACTORY: Optional[Callable[[Optional[str]], Any]] = None


def set_model_factory(factory: Optional[Callable[[Optional[str]], Any]]) -> None:
    """Tests: replace the model builder (None restores configured provider)."""
    global _FACTORY
    _FACTORY = factory


def available() -> bool:
    if _FACTORY is not None:
        return True
    return settings.model_configured


def chat_model(effort: Optional[str] = None):
    if _FACTORY is not None:
        return _FACTORY(effort)
    from app.core.model_provider import langchain_chat
    from app.services.llm_service import LLMService
    return langchain_chat(LLMService._effective_effort(effort))


def callbacks() -> list:
    """Langfuse tracing for LangChain calls (silently off if unavailable)."""
    try:
        from app.services.langfuse_service import get_client
        if get_client() is None:
            return []
        from langfuse.langchain import CallbackHandler
        class SafeCallbackHandler(CallbackHandler):
            def on_llm_error(self,error,*args,**kwargs):
                # Provider bodies can echo credentials; telemetry records only the class.
                return super().on_llm_error(RuntimeError(type(error).__name__),*args,**kwargs)
        return [SafeCallbackHandler()]
    except Exception:
        return []


def record_usage(message: Any, operation: str) -> None:
    """Add a LangChain response's tokens to the request's usage tracker."""
    try:
        from app.services.llm_service import _USAGE_TRACKER
        tracker = _USAGE_TRACKER.get()
        usage = getattr(message, "usage_metadata", None) or {}
        if usage:
            from app.services.llm_service import process_tally
            process_tally(usage.get("input_tokens", 0), usage.get("output_tokens", 0))
        if tracker is not None and usage:
            tracker.add(model=settings.llm_model, operation=operation,
                        input_tokens=usage.get("input_tokens", 0), output_tokens=usage.get("output_tokens", 0),
                        total_tokens=usage.get("total_tokens", 0))
    except Exception:
        logger.debug("Usage recording failed", exc_info=True)
