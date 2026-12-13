"""Which policy page governs a rule: found from the indexed policy text, never from page numbers in code.

Each rule type (single issuer, sector, asset class, alternatives, cash buffer, risk tier, escalation, concentration breach) has a phrase pattern. Every
line of every candidate policy page is scored as a rule statement:

    1 (phrase) + 1 (limit wording) + 1 ("Label: ..." form) + one per applied limit value in the line

and a page scores its best statement plus the applied values found anywhere on it (table cells such as
"66 – 80" sit on their own lines). The best page governs; a runner-up that states a *different* limit is a
conflict a human must reconcile. A rule type with no statement scoring at least 2 has no governing page:
callers fall back to normal retrieval.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Iterable

from sqlalchemy import select

from app.db.models import DocumentChunk, DocumentRecord
from app.db.session import SessionLocal

SHARED_OWNER = "demo-public"

RULE_TYPES: dict[str, re.Pattern] = {
    "single_issuer": re.compile(
        r"\bsingle[- ](?:issuer|stock|security|company|name|position)s?\b|\bper (?:issuer|stock|company|security)\b|"
        r"\bany (?:one|single) (?:issuer|stock|company|security)\b|\bmax(?:imum)? position(?: size)?\b|\bposition (?:size|limit)s?\b", re.I),
    "sector": re.compile(
        r"\bsector (?:concentration|exposure|limits?|allocation|caps?|weights?)\b|\bper sector\b|\bsingle sector\b|\bany (?:one )?sector\b", re.I),
    "asset_class": re.compile(
        r"\basset[- ]class(?:es)?\b|\basset (?:allocation|mix)\b|\ballocation (?:bands?|ranges?|mix)\b|"
        r"\bequity\s*/\s*(?:debt|bonds?)\b", re.I),
    "alternatives": re.compile(r"\balternatives?\b|\breal estate\b|\bcommodities\b|\bhedge funds?\b", re.I),
    "concentration_breach": re.compile(r"\bconcentration breach\b|\bconcentration.*\bNAV\b", re.I),
    "cash_buffer": re.compile(
        r"\b(?:cash|liquid(?:ity)?) (?:buffer|reserves?|cushion)\b|\bminimum liquid\w*\b|\bliquid buffer\b|"
        r"\bcash (?:holdings?|allocation|weight)\b|\bliquidatable\b", re.I),
    "risk_tier": re.compile(
        r"\bmax(?:imum)? position(?: size)?\b|\b(?:risk|classification) tiers?\b|\bscore ranges?\b|\btiers? \(?\s*[1-5](?:\s*[–-]\s*[1-5])?\s*\)?(?!\s*capital)", re.I),
    "escalation": re.compile(
        r"\bescalation (?:triggers?|flag|matrix)\b|\bescalation_flag\b|\btriggers? (?:immediate|escalation|enhanced)\b|"
        r"\bmandatory escalation\b|\bnotification within\b", re.I),
}
LIMIT_TYPES = ("single_issuer", "sector", "asset_class", "cash_buffer", "alternatives", "concentration_breach")   # a different value on another page = conflict
# Capital-adequacy tiers (Basel "Tier 1 capital", CET1) are not risk-classification tiers.
_EXCLUDE = {"risk_tier": re.compile(r"\bcapital\b|\bCET1\b|\bAT1\b|\bBasel\b", re.I)}
_LIMIT_WORD = re.compile(r"\b(?:limits?|cap(?:ped)?|must not exceed|not exceed|exceeds?|maximum|max|minimum|at least|below|"
                         r"above|remain|no single|triggers?)\b", re.I)
_LABELLED = re.compile(r"^\s*(?:\d+[.)]\s*)?[A-Z][A-Za-z&/'\- ]{2,40}:\s")
_NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.]*\d)")
# Retrieval query per rule type when no page states the rule (normal retrieval fallback).
QUERIES = {"alternatives": "alternatives real estate commodities hedge funds cap", "concentration_breach": "concentration breach percentage NAV escalation",
    "single_issuer": "single issuer concentration limit per stock",
    "sector": "sector concentration limit per sector",
    "asset_class": "asset class allocation limit",
    "cash_buffer": "minimum cash liquidity buffer",
    "risk_tier": "risk classification tiers score range",
    "escalation": "risk score escalation trigger",
}
LABELS = {"alternatives": "Alternatives limits", "concentration_breach": "Concentration breach limits", "single_issuer": "Single-issuer limits", "sector": "Sector limits", "asset_class": "Asset-class limits",
          "cash_buffer": "Cash buffer limits", "risk_tier": "risk tiers", "escalation": "escalation trigger"}
_QUESTION = {
    "alternatives": re.compile(r"\balternatives?\b|\breal estate\b|\bcommodities\b|\bhedge funds?\b", re.I),
    "concentration_breach": re.compile(r"\bconcentration breach\b|\bNAV\b", re.I),
    "single_issuer": re.compile(r"\bsingle[- ](?:issuer|stock|company)|\bissuer\b|\bone (?:stock|company)\b|\bconcentrat", re.I),
    "sector": re.compile(r"\bsectors?\b", re.I),
    "asset_class": re.compile(r"\basset[- ](?:mix|class|allocation)|\bequity\s*/\s*debt\b|\ballocation mix\b", re.I),
    "cash_buffer": re.compile(r"\bcash\b|\bliquid(?:ity)? buffer\b|\bliquidity\b", re.I),
    "risk_tier": re.compile(r"\btiers?\b|\brisk (?:level|classification)\b|\bmax(?:imum)? position(?: size)?\b", re.I),
    "escalation": re.compile(r"\bescalat\w*", re.I),
}


@dataclass(frozen=True)
class RuleSource:
    rule_type: str
    document_id: str
    page_number: int
    filename: str
    title: str
    chunk_uid: str
    text: str            # the page's full indexed text (quoted in answers)
    statement: str       # the best rule sentence on the page
    values: tuple        # numbers stated in that sentence
    score: float

    @property
    def label(self) -> str:
        return f"{self.title} p.{self.page_number}"

    def ref(self) -> dict:
        return {"policy_id": self.document_id, "page": self.page_number, "title": self.title, "filename": self.filename,
                "chunk_uid": self.chunk_uid, "statement": self.statement, "label": self.label}


def _numbers(text: str) -> set[float]:
    return {float(n) for n in _NUMBER.findall(text or "")}


def _lines(text: str) -> list[str]:
    out = []
    for raw in (text or "").splitlines():
        # PDF table cells run together ("flag set5% of portfolio"): restore the space, as the policy summary does.
        line = re.sub(r"([a-z]{3,})(\d)", r"\1 \2", raw).strip()
        if line:
            out.append(line)
    return out


def score_page(text: str, rule_type: str, values: Iterable[float] = ()) -> tuple[float, str, tuple]:
    """(score, best statement, numbers in it) for one page; score 0 when the page states no such rule."""
    pattern, exclude = RULE_TYPES[rule_type], _EXCLUDE.get(rule_type)
    applied = {float(v) for v in values}
    best, statement, hits = 0.0, "", 0
    for line in _lines(text):
        if not pattern.search(line) or (exclude and exclude.search(line)):
            continue
        hits += 1
        nums = _numbers(line)
        s = 1 + bool(_LIMIT_WORD.search(line)) + bool(_LABELLED.match(line)) + len(applied & nums)
        if s > best:
            best, statement = float(s), line
    if best < 2:
        return 0.0, "", ()
    on_page = len(applied & _numbers(text))
    return best + on_page + 0.01 * hits, statement, tuple(sorted(_numbers(statement)))


def _candidates(db, document_ids, owner_sub):
    stmt = select(DocumentChunk, DocumentRecord).join(DocumentRecord, DocumentRecord.document_uid == DocumentChunk.document_uid)
    if document_ids is not None:
        stmt = stmt.where(DocumentChunk.document_uid.in_(list(document_ids)))
    owners = {SHARED_OWNER} | ({owner_sub} if owner_sub else set())
    stmt = stmt.where(DocumentRecord.owner_sub.in_(owners))
    return db.execute(stmt.order_by(DocumentChunk.document_uid, DocumentChunk.page_number, DocumentChunk.id)).all()


def governing_pages(rule_types: Iterable[str], *, values: dict | None = None, document_ids: Iterable[str] | None = None,
                    owner_sub: str | None = None, db=None) -> dict[str, list[RuleSource]]:
    """Rule type -> pages stating that rule, best first ([] when none does)."""
    from app.services.document_names import friendly_name
    types = [t for t in dict.fromkeys(rule_types) if t in RULE_TYPES]
    values = values or {}
    own = db is None
    db = db or SessionLocal()
    try:
        rows = _candidates(db, document_ids, owner_sub)
    finally:
        if own:
            db.close()
    pages: dict[tuple, tuple] = {}
    for chunk, doc in rows:            # a page split into several chunks is scored as one page
        key = (chunk.document_uid, chunk.page_number)
        if key in pages:
            pages[key][2].append(chunk)
        else:
            pages[key] = (chunk, doc, [chunk])
    out: dict[str, list[RuleSource]] = {}
    for rule_type in types:
        found = []
        for (uid, page), (first, doc, chunks) in pages.items():
            text = "\n".join(c.chunk_text or "" for c in chunks)
            score, statement, nums = score_page(text, rule_type, values.get(rule_type, ()))
            if score:
                # Cite the one chunk holding the statement (its uid and its text), so evidence verification matches.
                chunk = next((c for c in chunks if statement[:40] in "\n".join(_lines(c.chunk_text or ""))), first)
                text = chunk.chunk_text or ""
                found.append(RuleSource(rule_type, uid, int(page), chunk.source_filename or doc.filename or uid,
                                        friendly_name(doc.filename, document_id=uid), chunk.chunk_uid, text, statement, nums, score))
        out[rule_type] = sorted(found, key=lambda s: (-s.score, s.document_id, s.page_number))
    return out


def select_sources(found: dict[str, list[RuleSource]]) -> tuple[list[RuleSource], list[tuple[RuleSource, RuleSource]]]:
    """The governing page per rule type, plus a runner-up stating a different limit (returned as a conflict)."""
    chosen, conflicts, seen = [], [], set()
    for rule_type, ranked in found.items():
        if not ranked:
            continue
        picks = [ranked[0]]
        if rule_type in LIMIT_TYPES:
            other = next((s for s in ranked[1:] if s.values and set(s.values) != set(ranked[0].values)), None)
            if other:
                picks.append(other)
                conflicts.append((ranked[0], other))
        for s in picks:
            if (s.document_id, s.page_number) not in seen:
                seen.add((s.document_id, s.page_number))
                chosen.append(s)
    return chosen, conflicts


def rule_types_for(question: str) -> list[str]:
    return [t for t, p in _QUESTION.items() if p.search(question or "")]


# Reference-pack lookups for pure checks (finance.policy, portfolio pages): cached, never raising.
_TTL, _MISS_TTL = 300.0, 30.0


def clear_cache() -> None:
    _RANKED_CACHE.clear()


_RANKED_CACHE: dict[str, tuple[float, list[RuleSource]]] = {}


def reference_sources(rule_type: str) -> list[RuleSource]:
    """Cached ranked shared reference pages, including competing limits."""
    hit = _RANKED_CACHE.get(rule_type)
    if hit and time.monotonic() < hit[0]:
        return list(hit[1])
    try:
        from app.data.capstone import POLICY_IDS
        from app.finance.policy import APPLIED_VALUES
        sources = governing_pages([rule_type], values=APPLIED_VALUES, document_ids=POLICY_IDS).get(rule_type, [])
    except Exception:
        sources = []
    _RANKED_CACHE[rule_type] = (time.monotonic() + (_TTL if sources else _MISS_TTL), sources)
    return list(sources)


def reference(rule_type: str) -> RuleSource | None:
    """The shared reference pack's governing page, or None when unavailable."""
    sources = reference_sources(rule_type)
    return sources[0] if sources and _still_shared(sources[0]) else None


def _still_shared(src: RuleSource) -> bool:
    """Fresh ownership check on every use: a cached page whose document stopped being shared is not served."""
    try:
        with SessionLocal() as db:
            owner = db.scalar(select(DocumentRecord.owner_sub)
                              .join(DocumentChunk, DocumentChunk.document_uid == DocumentRecord.document_uid)
                              .where(DocumentChunk.chunk_uid == src.chunk_uid))
        return owner == SHARED_OWNER
    except Exception:
        return False


def reference_ref(rule_type: str) -> dict:
    """policy_id / page / title / label of the governing page; all None when it cannot be found."""
    src = reference(rule_type)
    return src.ref() if src else {"policy_id": None, "page": None, "title": None, "filename": None, "chunk_uid": None,
                                  "statement": None, "label": None}
