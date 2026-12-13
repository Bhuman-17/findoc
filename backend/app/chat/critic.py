"""Critic agent: reviews a composed research answer before the user sees it.

Deterministic checks (no model call):
- every bracketed source label exists ([W2] must be a real source);
- every number in the answer is grounded in the question, the evidence ledger or
  a source excerpt (dates, years, small counts and label digits are ignored);
- no internal audit labels (NOT VERIFIED, NOT DISCLOSED, INFERENCE, ...).

Only when a check fails and sources exist does the graph run ONE revision call,
so a clean answer costs nothing extra.
"""
from __future__ import annotations

import re
from typing import Any

AUDIT_LABELS = re.compile(r"\b(?:NOT VERIFIED|NOT DISCLOSED|NOT APPLICABLE|INFERENCE|REPORTED|DERIVED)\b")
_LABEL = re.compile(r"\[[^\]\n]{0,200}\]")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}[- ]" + _MONTH + r"[- ,]+\d{2,4}\b|\b"
                   + _MONTH + r"\.? \d{1,2},? \d{4}\b", re.I)
_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![\w])")


def numbers(text: str) -> list[tuple[str, float, int]]:
    """(as written, value, decimals) for each number worth checking."""
    clean = _DATE.sub(" ", _LABEL.sub(" ", text or ""))
    out = []
    for m in _NUM.finditer(clean):
        raw = m.group(1)
        plain = raw.replace(",", "")
        try:
            value = float(plain)
        except ValueError:
            continue
        decimals = len(plain.split(".")[1]) if "." in plain else 0
        percent = clean[m.end():m.end() + 2].lstrip().startswith("%")
        if decimals == 0 and not percent and (value <= 31 or 1900 <= value <= 2100):
            continue   # counts, day numbers, "1, 3 and 5 years", years
        out.append((raw, value, decimals))
    return out


def _corpus(question: str, result: Any) -> list[float]:
    parts = [question or ""]
    for e in getattr(result, "evidence", []) or []:
        parts += [str(e.get("display_value") or ""), str(e.get("raw_value") or ""), str(e.get("period") or ""),
                  " ".join(str(i) for i in (e.get("inputs") or []))]
    for s in getattr(result, "sources", []) or []:
        parts += [str(s.get("title") or ""), str(s.get("excerpt") or "")]
    parts += list(getattr(result, "notes", []) or [])
    values = []
    for raw in _NUM.findall(" ".join(parts)):
        try:
            values.append(float(raw.replace(",", "")))
        except ValueError:
            pass
    return values


def _close(value: float, target: float, tolerance: float) -> bool:
    return abs(value - target) <= max(tolerance, 0.005 * abs(target))


def _evidence_values(result: Any) -> list[float]:
    out = []
    for e in getattr(result, "evidence", []) or []:
        v = e.get("raw_value")
        if isinstance(v, (int, float)) and v:
            out.append(float(v))
    return list(dict.fromkeys(out))[:20]


def _grounded(value: float, decimals: int, corpus: list[float], evidence: list[float] | None = None) -> bool:
    tolerance = 0.5 * 10 ** -decimals
    for c in corpus:
        if _close(value, c, tolerance) or _close(value, c * 100, tolerance):   # 0.18 -> 18%
            return True
    # Simple arithmetic on two structured evidence figures (difference, ratio, % change, sum) is
    # traceable, not invented (live eval: "1.96x" and "776.30" between two quotes triggered rewrites).
    # Only ledger values qualify, so free text cannot make arbitrary numbers look grounded.
    pool = evidence or []
    for i, a in enumerate(pool):
        for b in pool[i + 1:]:
            for derived in (a - b, b - a, a + b, a / b, b / a, (a - b) / b * 100, (b - a) / a * 100,
                            (a - b) * 100, (b - a) * 100,       # percentage points when ledger holds fractions
                            a / b * 100, b / a * 100):          # a margin: profit / revenue × 100 (live eval mixed-1)
                if _close(value, abs(derived), tolerance) or _close(value, derived, tolerance):
                    return True
    return False


_EVIDENCE_REF = re.compile(r"\[([^\]\n]{1,120})\]")


def remap_evidence_labels(answer: str, result: Any) -> str:
    """The composer sees ledger rows as E1, E2, ...; when it cites [E2] instead of the row's source,
    replace it with that row's real label (live eval: '[E1] [E2]' failed the citation check)."""
    rows = list(getattr(result, "evidence", []) or [])

    def fix_group(m):
        tokens = [t.strip() for t in m.group(1).split(",")]
        if not any(re.fullmatch(r"E\d+", t) for t in tokens):
            return m.group(0)
        out = []
        for t in tokens:
            if re.fullmatch(r"E\d+", t):
                i = int(t[1:]) - 1
                cid = rows[i].get("citation_id") if 0 <= i < len(rows) else None
                if cid:
                    out.append(cid)
            else:
                out.append(t)
        out = list(dict.fromkeys(out))
        return "[" + ", ".join(out) + "]" if out else ""
    text = _EVIDENCE_REF.sub(fix_group, answer or "")
    return re.sub(r"(\[([A-Z]\d+)\])(\s*\1)+", r"\1", text)


_LABEL = re.compile(r"\[[^\]\n]*\b[A-Z]\d+\b[^\]\n]*\]")


def cite_uncited_figures(answer: str, result: Any) -> str:
    """A line that quotes a figure from a labelled ledger row or document passage but carries no label
    gets that source's label (code, no model call; live eval mixed-1 2026-11-12: the report's margins
    were stated without [S#], so the citation check failed)."""
    owners: list[tuple[str, str]] = []
    docs = [s for s in getattr(result, "sources", []) or [] if s.get("source_type") == "DOCUMENT" and s.get("citation_id")]

    def passage_for(row: dict) -> str | None:
        """A report metric (or a margin computed from it) cites the passage of the same document and page,
        else that document's income-statement passage, else its first passage."""
        same = [s for s in docs if row.get("document_id") and s.get("document_id") == row.get("document_id")]
        page = row.get("page_number") or row.get("source_page")
        for s in same:
            if page and s.get("page_number") == page:
                return s["citation_id"]
        for s in same:
            if re.search(r"income statement|profit and loss|statement of profit", str(s.get("excerpt") or ""), re.I):
                return s["citation_id"]
        return same[0]["citation_id"] if same else None

    for e in getattr(result, "evidence", []) or []:
        cid = e.get("citation_id") or passage_for(e)
        shown = str(e.get("display_value") or "").strip()
        if cid and shown and re.search(r"\d", shown):
            owners.append((shown, cid))
    for s in getattr(result, "sources", []) or []:
        if s.get("source_type") == "DOCUMENT" and s.get("citation_id"):
            for raw in re.findall(r"\d[\d,]*\.\d+%?|\d{1,3}(?:,\d{2,3})+(?:\.\d+)?", str(s.get("excerpt") or "")):
                owners.append((raw, s["citation_id"]))
    if not owners:
        return answer
    lines = (answer or "").split("\n")
    for i, line in enumerate(lines):
        if not line.strip() or _LABEL.search(line) or line.lstrip().startswith("|"):
            continue
        found = [cid for shown, cid in owners if re.search(r"(?<![\d.])" + re.escape(shown) + r"(?![\d])", line)]
        if found:
            lines[i] = line.rstrip() + " [" + ", ".join(dict.fromkeys(found[:3])) + "]"
    return "\n".join(lines)


def strip_unknown_labels(answer: str, unknown: list[str]) -> str:
    """Remove citation tokens that point at no source ([C1] when no calculator ran)."""
    text = answer or ""
    for lab in unknown:
        text = re.sub(r"\[\s*" + re.escape(lab) + r"\s*\]", "", text)               # [C1]
        text = re.sub(r"(\[[^\]\n]*?)\s*,\s*" + re.escape(lab) + r"\b", r"\1", text)  # [M1, C1]
        text = re.sub(r"\[\s*" + re.escape(lab) + r"\s*,\s*", "[", text)               # [C1, M1]
    return re.sub(r"[ \t]+([.,;:)])", r"\1", text)


def review(question: str, answer: str, result: Any) -> dict:
    """Return {'ok', 'issues', 'ungrounded', 'unknown_labels', 'audit_labels'}."""
    from app.services.chat_agent import check_labels
    issues: list[str] = []
    labels = check_labels(answer, result)
    if labels.get("unknown"):
        issues.append("Uses source labels that do not exist: " + ", ".join(labels["unknown"]) + ".")
    corpus = _corpus(question, result)
    evidence = _evidence_values(result)
    ungrounded = [raw for raw, value, decimals in numbers(answer) if not _grounded(value, decimals, corpus, evidence)]
    ungrounded = list(dict.fromkeys(ungrounded))[:6]
    if ungrounded and (getattr(result, "sources", None) or getattr(result, "evidence", None)):
        issues.append("These numbers are not in the sources or evidence: " + ", ".join(ungrounded)
                      + ". Remove them or show how they were computed from sourced figures.")
    audit = sorted(set(AUDIT_LABELS.findall(answer or "")))
    if audit:
        issues.append("Contains internal audit labels (" + ", ".join(audit) + "); write plainly instead, e.g. "
                      "\"I couldn't find X in the sources\".")
    return {"ok": not issues, "issues": issues, "ungrounded": ungrounded,
            "unknown_labels": labels.get("unknown") or [], "audit_labels": audit,
            "method": "Deterministic critic: label existence, number grounding against sources, plain-language check."}


def revise(question: str, answer: str, result: Any, issues: list[str]) -> str:
    """One revision call with the critic's findings; returns the original answer on failure."""
    from app.core.settings import settings
    from app.services.chat_agent import COMPOSER_RULES, compose_prompt
    from app.services.llm_service import llm_service
    from app.services.prompt_contracts import resolve
    from app.services.prompts import answer_prompt
    system = answer_prompt() + resolve("findoc-agent-composer-rules", COMPOSER_RULES)
    user = (compose_prompt(question, result) + "\n\n<previous_draft>\n" + (answer or "")[:6000] + "\n</previous_draft>\n"
            "A reviewer found these problems in the previous draft:\n" + "\n".join(f"- {i}" for i in issues) +
            "\nRewrite the complete answer for the user, fixing every problem. Keep correct content and citations; "
            "use only the source labels listed above.")
    try:
        text = llm_service.complete(system, user, 0.1, reasoning_effort=settings.chat_reasoning_effort or None)
    except Exception:
        return answer
    return text if (text or "").strip() else answer
