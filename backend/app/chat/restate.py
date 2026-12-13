"""First text within a second (MASTER RUN 4, 2.6): a plain restatement of the question and where the answer will come
from, sent as a draft event as soon as the scope is known — before the router, retrieval or composer run. Code only,
no model call. It is shown above the streamed answer (never mixed into it) and replaced by the verified answer."""
from __future__ import annotations

import re

MAX_CHARS = 140


def _question(message: str) -> str:
    q = " ".join(str(message or "").split())
    while True:
        trimmed = re.sub(r"^(?:hi|hello|hey|please|pls|can you|could you|would you)\b[,\s]*", "", q, flags=re.I)
        if trimmed == q:
            break
        q = trimmed
    if len(q) > MAX_CHARS:
        cut = q.rfind(" ", 0, MAX_CHARS)
        q = q[: cut if cut > 40 else MAX_CHARS].rstrip(",;: ") + "…"
    return q.rstrip("?.! ")


def restatement(message: str, scope_labels: list[str], policy_scope: bool = False) -> str:
    q = _question(message)
    if not q:
        return ""
    if policy_scope:
        where = "the policy documents"
    elif len(scope_labels) == 1:
        where = scope_labels[0]
    elif scope_labels:
        where = f"your {len(scope_labels)} selected reports"
    else:
        where = "the best available sources"
    return f"Looking into: “{q}” — using {where}."
