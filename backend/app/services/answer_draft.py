"""Live draft relay for Ask FinDoc streaming.

The model's partial output is shown to the user while the answer is generated,
but it is only a *draft*: the verified final answer (numeric/citation checks,
full Guardrails sanitization, advice notes) always replaces it.

Safety properties kept for the draft itself:
- Deterministic PII redaction runs on every emitted snapshot.
- A trailing hold-back window keeps partially generated tokens (e.g. an e-mail
  address or phone number not yet complete enough to match a redaction pattern)
  off the screen until more text arrives; the tail is never streamed, the final
  answer delivers it.
- Emission is throttled, so a long answer cannot flood the event stream.

Pure standard library: no FastAPI/OpenAI imports, so it is unit-testable offline.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable

_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
# Explicit international-style phone numbers only; financial decimals and
# account-like values are deliberately not treated as phone numbers.
_PHONE = re.compile(r"(?<!\d)\+\d{1,3}[ -](?:\d[ -]?){8,12}\d(?!\d)")


def redact_pii(text: str) -> str:
    """Deterministic PII redaction shared by drafts and the final sanitizer."""
    text = _EMAIL.sub("[REDACTED_EMAIL]", text)
    return _PHONE.sub("[REDACTED_PHONE]", text)


class DraftRelay:
    """Turns accumulated model text into throttled, redacted draft events.

    ``sink(event)`` receives ``{"delta": str}`` when the visible draft only grew,
    or ``{"text": str, "reset": True}`` when earlier visible text changed (for
    example a tenacity retry restarted generation, or redaction rewrote a span).
    Thread-safe: the LLM client calls it from a worker thread.
    """

    def __init__(
        self,
        sink: Callable[[dict[str, Any]], None],
        *,
        redact: Callable[[str], str] = redact_pii,
        min_interval: float = 0.12,
        holdback: int = 48,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._sink = sink
        self._redact = redact
        self._min_interval = min_interval
        self._holdback = holdback
        self._clock = clock
        self._lock = threading.Lock()
        self._visible = ""
        self._last_emit = float("-inf")
        self.events = 0

    def _cut(self, accumulated: str) -> str:
        limit = len(accumulated) - self._holdback
        if limit <= 0:
            return ""
        # End on whitespace so a word/number is never shown half-written.
        boundary = max(accumulated.rfind(" ", 0, limit), accumulated.rfind("\n", 0, limit))
        return accumulated[: boundary + 1] if boundary >= 0 else ""

    def __call__(self, accumulated: str) -> None:
        now = self._clock()
        with self._lock:
            if now - self._last_emit < self._min_interval:
                return
            # Redact the full text *before* cutting: a cut that lands inside a
            # complete phone number/e-mail would otherwise defeat the pattern and
            # expose a fragment. Incomplete PII is at the tail, inside the hold-back.
            candidate = self._cut(self._redact(accumulated or ""))
            if candidate == self._visible:
                return
            if candidate.startswith(self._visible):
                event: dict[str, Any] = {"delta": candidate[len(self._visible):]}
            else:
                event = {"text": candidate, "reset": True}
            self._visible = candidate
            self._last_emit = now
            self.events += 1
        self._sink(event)

    @property
    def visible(self) -> str:
        return self._visible
