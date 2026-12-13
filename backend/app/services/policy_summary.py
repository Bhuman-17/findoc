"""Policy documents get a policy summary, not Revenue / Net income tiles (P1.2, live 2026-11-13).

Deterministic: rule sentences are copied verbatim from the indexed pages, grouped into key limits, tiers,
escalation and review rules, each with its page. Nothing is paraphrased or invented.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from app.db.models import DocumentChunk, DocumentRecord
from app.db.session import SessionLocal

_BULLET = re.compile(r"^\s*(?:[•\-•*]|\d+[.)])\s*")
_NUM = re.compile(r"\d")
GROUPS = (
    ("limits", "Key limits", re.compile(r"\b(?:limit|cap(?:ped)?|must not exceed|not exceed|below|at least|minimum|maximum|max\b|"
                                         r"no single|buffer|ratio must|remain above|requirement)\b", re.I)),
    ("tiers", "Risk tiers", re.compile(r"\btier\b|\bscore\b.*\b(?:low|moderate|medium|high|critical)\b|\b(?:low|moderate|medium|high|critical)\b.*\bscore\b", re.I)),
    ("escalation", "Escalation", re.compile(r"\b(?:escalat\w*|notif\w*|trigger\w*|within \d+ (?:hours?|days?|business days?)|breach\w*|flag(?:ged)?)\b", re.I)),
    ("review", "Review and approval", re.compile(r"\b(?:approv\w*|review\w*|board|committee|sign[- ]off|human analyst|audit)\b", re.I)),
)


def _sorted(items):
    from app.services.key_numbers import sorted_limits
    return sorted_limits(items)


def is_policy(doc: Any) -> bool:
    from app.data.capstone import POLICY_IDS
    if not doc:
        return False
    if getattr(doc, "document_uid", None) in POLICY_IDS or str(getattr(doc, "company_name", "")).casefold() == "findoc educational policy":
        return True
    # 3.2: a user's own policy upload ("Investment_Policy.pdf", "Risk guidelines") gets the policy view too.
    name = str(getattr(doc, "filename", "") or "")
    return bool(re.search(r"polic(?:y|ies)|guidelines?|framework|mandate|rulebook", name, re.I)
                and not re.search(r"annual\s*report|results|quarter|earnings|press", name, re.I))


def _sentences(text: str):
    for raw in (text or "").splitlines():
        line = _BULLET.sub("", raw).strip()
        # PDF table cells run together ("escalation2% of portfolio", "initiatedCIO"): restore the space.
        line = re.sub(r"([a-z]{3,})(\d)", r"\1 \2", re.sub(r"([a-z]{2,})([A-Z][a-z]|[A-Z]{2,})", r"\1 \2", line))
        if 25 <= len(line) <= 260 and _NUM.search(line) and not line.lower().startswith(("page ", "source:")):
            yield line


def summarize(document_uid: str, *, per_group: int = 6) -> dict:
    with SessionLocal() as db:
        doc = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == document_uid))
        if doc is None:
            raise ValueError("Document not found")
        chunks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_uid == document_uid)
                                 .order_by(DocumentChunk.page_number, DocumentChunk.id)))
    seen: set[str] = set()
    groups = {key: [] for key, _, _ in GROUPS}
    for chunk in chunks:
        for line in _sentences(chunk.chunk_text):
            norm = re.sub(r"\s+", " ", line.casefold())
            if norm in seen:
                continue
            for key, _label, pattern in GROUPS:          # first matching group wins: each rule appears once
                if pattern.search(line) and len(groups[key]) < per_group:
                    groups[key].append({"text": line, "page": chunk.page_number})
                    seen.add(norm)
                    break
    title = re.sub(r"^\d+_|\.pdf$", "", doc.filename or "", flags=re.I).replace("_", " ").strip() or doc.filename
    return {"mode": "policy", "document_id": document_uid, "company": title, "filename": doc.filename,
            "pages": doc.page_count, "passages": doc.chunk_count,
            "policy_summary": [{"key": key, "label": label, "items": groups[key]} for key, label, _ in GROUPS if groups[key]],
            # 3.2: the numeric limits strictest first, each with what it means for the user.
            "limits_sorted": _sorted(groups["limits"]),
            "note": "Rules are quoted from the policy pages. Educational policy pack; not legal or regulatory advice.",
            "kpis": {}, "kpi_meta": {}, "revenue_trend": [], "segments": [], "risks": [], "ratios": [],
            "quality": {"pages": doc.page_count, "chunks": doc.chunk_count, "metrics": 0, "completeness": None}}
