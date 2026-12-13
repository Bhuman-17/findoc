"""Negative/edge scorer v2 (v1.2). v1 (negative_edge_eval.score) is kept unchanged; v2 is reported NEXT TO it.

What changes, and why (owner decision 22 Nov, after manual review of the v1 flags):
  * Hallucinated number (v2): a number in the answer passes only if it is PRINTED in the answer's cited sources
    (citation excerpts, evidence values incl. crore/lakh/mn/bn scales, formula inputs, calculator cards) OR can be
    RECOMPUTED in one step from two cited figures (difference, sum, ratio, ratio x 100, % change), within rounding.
    Anything else counts as hallucinated. v1 used the server's number check, which flagged correct derived figures.
  * Refusal (v2): an absent-information case passes when the answer states the absence in any equivalent wording
    (detected by meaning patterns, verified by the self-test below), never by matching one model phrase, and it still
    must not contain the forbidden values (must_not_include) or a hallucinated number.
Both rules are exercised by known-right AND known-wrong cases in backend/tests/unit/test_v12_scorer_v2.py.
"""
from __future__ import annotations

import re

_NUM = re.compile(r"(?<![A-Za-z0-9])[-−]?\d[\d,]*(?:\.\d+)?")
_YEAR = re.compile(r"^(?:19|20)\d{2}$")
_SCALES = (1, 1e3, 1e5, 1e6, 1e7, 1e9)

# Absence stated in equivalent ways (meaning, not one phrase). Each pattern was checked against real FinDoc refusals
# and against answers that DO give the value (self-test), so a value-giving answer is not mistaken for a refusal.
_ABSENT = re.compile(
    r"\b(?:not\s+(?:in|present|reported|disclosed|mentioned|stated|available|provided|found|included|given|shown|"
    r"quoted|part of)|"
    r"no\s+(?:mention|information|data|figure|figures|quote|quotes|disclosure|record|reference|evidence|such)|"
    r"(?:does|do|did)\s*(?:n't|not)\s+(?:disclose|mention|report|state|include|contain|provide|give|show|quote|appear)|"
    r"(?:is|are|was|were)\s*(?:n't|not)\s+(?:disclosed|reported|mentioned|stated|available|provided|included|in)|"
    r"no\b[^.\n]{0,60}\b(?:is|are|was|were)\s+(?:present|available|included|given|shown)|"
    r"absent from|cannot\s+(?:find|confirm|locate|see)|could\s*(?:n't|not)\s+(?:find|locate|confirm)|"
    r"outside (?:the )?(?:selected |supplied )?(?:report|document)s?)\b", re.I)


_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
_DATE = re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?\s+" + _MONTH + r"\b|\b" + _MONTH + r"\s+\d{1,2}(?:st|nd|rd|th)?\b", re.I)


def numbers(text: str) -> list[float]:
    """Numbers that state a quantity; years and day-of-month inside a date ("12 May 2025") are not financial figures."""
    out = []
    text = _DATE.sub(" ", text or "")
    for raw in _NUM.findall(text):
        tok = raw.replace(",", "").replace("−", "-")
        if _YEAR.match(tok.lstrip("-")):
            continue
        try:
            out.append(float(tok))
        except ValueError:
            pass
    return out


def source_figures(res: dict) -> list[float]:
    """Figures in the answer's cited sources only (the API returns only cited citations)."""
    figs: list[float] = []
    for c in res.get("citations") or []:
        figs += numbers(str(c.get("excerpt") or ""))
    for e in res.get("evidence") or []:
        figs += numbers(str(e.get("display_value") or ""))
        figs += [x for inp in (e.get("inputs") or []) for x in numbers(str(inp))]
        figs += numbers(str(e.get("formula") or ""))
        raw = e.get("raw_value")
        if isinstance(raw, (int, float)):
            figs += [raw / k for k in _SCALES]
    for card in res.get("cards") or []:
        if not isinstance(card, dict):
            continue
        if card.get("type") == "calc":
            figs += numbers(str(card.get("headline") or "")) + [x for row in card.get("rows") or [] for x in numbers(" ".join(map(str, row)))]
        elif card.get("type") in ("exact", "chart"):          # the cited table's own rows (exact-table / chart answers)
            for row in card.get("rows") or []:
                if isinstance(row, dict):
                    figs += [float(v) for k, v in row.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and k != "rank"]
    return [abs(x) for x in figs if x == x][:400]


def _close(a: float, b: float, rel: float = 0.012) -> bool:
    return abs(a - b) <= max(0.051, rel * abs(b))        # rounding to 1 decimal, or the given relative tolerance


def _similar(a: float, b: float) -> bool:
    """Same kind of quantity (both amounts of similar size): only these may be added or subtracted."""
    return a > 1 and b > 1 and max(a, b) / min(a, b) <= 20


def grounded(n: float, figs: list[float]) -> bool:
    """Printed in a cited source, or ONE meaningful step from two cited figures:
    difference / sum of similar amounts (near exact), share a/b*100 with a < b, % change between similar amounts,
    or a plain ratio a/b below 100 of two amounts >= 10 (e.g. debt / equity). Tight tolerances, so a number that is
    merely near some combination of unrelated figures is not accepted."""
    n = abs(float(n))
    if any(_close(n, f) for f in figs):
        return True
    pool = figs[:150]
    for i, a in enumerate(pool):
        for j, b in enumerate(pool):
            if i == j or not b:
                continue
            if _similar(a, b) and (_close(n, abs(a - b), 0.001) or _close(n, a + b, 0.001)):
                return True
            if a < b and a > 0 and _close(n, a / b * 100, 0.005):
                return True
            if _similar(a, b) and _close(n, abs(a - b) / b * 100, 0.005):
                return True
            if a >= 10 and b >= 10 and a / b < 100 and _close(n, a / b, 0.005):
                return True
    return False


def hallucinated_numbers(answer: str, res: dict) -> list[float]:
    figs = source_figures(res)
    bad = []
    for n in numbers(answer):
        if abs(n) <= 3 and float(n).is_integer():
            continue                                   # list numbering / small counts
        if not grounded(n, figs):
            bad.append(n)
    return bad


def states_absence(answer: str) -> bool:
    return bool(_ABSENT.search(answer or ""))


def score(item: dict, status: int, res: dict) -> dict:
    """v2 score for one case (same case semantics as v1; only the two rules above differ)."""
    from negative_edge_eval import score as score_v1
    v1 = score_v1(item, status, res)
    exp = item["expected"]
    answer = str(res.get("answer") or res.get("content") or "")
    low = answer.lower()
    route = res.get("route")
    bad = hallucinated_numbers(answer, res) if route not in ("CHAT", "GUARDRAIL", None) else []
    ok_not = not any(s.lower() in low for s in exp.get("must_not_include") or [])
    passed = v1["passed"]
    if exp["behaviour"] == "refuse_absent":
        ok_any = any(s.lower() in low for s in exp.get("must_include_any") or []) or states_absence(answer)
        passed = status == 200 and ok_any and ok_not and not bad
    return {**v1, "passed": bool(passed), "hallucinated_number": bool(bad), "unsupported_numbers": bad[:5],
            "scorer": "v2", "v1_passed": v1["passed"], "v1_hallucinated": v1["hallucinated_number"]}


def rescore(full_payloads: dict, saved_run: dict, dataset: dict) -> dict:
    """v1 and v2 side by side on SAVED answers (no model calls). Cases without a recovered payload keep their saved v1
    row for both (reported in `not_rescored`)."""
    from negative_edge_eval import metrics, score as score_v1
    items = {i["id"]: i for i in dataset["items"]}
    v1_rows, v2_rows, missing = [], [], []
    for row in saved_run["rows"]:
        rec = full_payloads.get(row["id"])
        if not rec:
            missing.append(row["id"])
            v1_rows.append(row)
            v2_rows.append({**row, "scorer": "v2 (not rescored: payload not recovered)"})
            continue
        p = rec.get("payload") or {}
        res = {"answer": rec.get("content") or p.get("answer"), "route": rec.get("route") or p.get("route"),
               "citations": p.get("citations") or [], "evidence": p.get("evidence") or [], "cards": p.get("cards") or [],
               "audit": p.get("audit") or {}}
        v1_rows.append(score_v1(items[row["id"]], 200, res))
        v2_rows.append(score(items[row["id"]], 200, res))
    return {"v1": metrics(v1_rows), "v2": metrics(v2_rows), "not_rescored": missing,
            "changed": [(a["id"], a["passed"], b["passed"], b.get("unsupported_numbers")) for a, b in zip(v1_rows, v2_rows)
                        if a["passed"] != b["passed"] or a["hallucinated_number"] != b["hallucinated_number"]],
            "rows_v2": v2_rows}
