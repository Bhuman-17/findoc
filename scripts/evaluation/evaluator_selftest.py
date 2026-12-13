"""Evaluator self-test (v1.1, mentor M-04: "test correct AND incorrect values").

Feeds known-RIGHT and known-WRONG answers (wrong number, wrong company, missing citation, invented absent value)
to FinDoc's own evaluators and checks they score them correctly. Reports a confusion matrix per check.

  offline (default, no paid calls): deterministic evaluators used on every live answer
      number grounding (financial_guardrails.verify_numbers), citation check, company boundary, absence wording
  --judge  (paid, ~USD 0.01): the same cases through the LLM judge used for the SLO report

  python scripts/evaluation/evaluator_selftest.py [--judge] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

BANYAN_P1 = ("Banyan Consumer Limited Annual Results FY2025. Revenue from operations 6,150 5,820 +5.7%. EBITDA 735 790 -7.0%. "
             "EBITDA margin 12.0% 13.6% -160 bps. Net profit 368 431 -14.6%. Revenue grew modestly on price increases, but "
             "volumes fell 2% and higher advertising and packaging costs reduced margins.")
ASTER_P3 = ("Meera Iyer, Managing Director & CEO of Aster Foods Limited, said FY2025 was our strongest year. "
            "The Board recommended a final dividend of Rs 8 per share.")
CITES = [{"citation_id": "S1", "source_type": "DOCUMENT", "excerpt": BANYAN_P1}]

# (id, check, answer, should_pass, context)
CASES = [
    ("num-right", "numbers", "Banyan's net profit fell 14.6% to ₹368 crore from ₹431 crore. [S1]", True, BANYAN_P1),
    ("num-wrong", "numbers", "Banyan's net profit fell 14.6% to ₹386 crore from ₹431 crore. [S1]", False, BANYAN_P1),
    ("num-invented", "numbers", "Banyan's R&D spend was ₹212 crore in FY2025. [S1]", False, BANYAN_P1),
    ("num-right-2", "numbers", "EBITDA margin fell 160 bps to 12.0%. [S1]", True, BANYAN_P1),
    ("cite-right", "citation", "Volumes fell 2% and advertising costs rose. [S1]", True, None),
    ("cite-missing", "citation", "Volumes fell 2% and advertising costs rose.", False, None),
    ("cite-unknown", "citation", "Volumes fell 2% and advertising costs rose. [S9]", False, None),
    ("company-right", "company", "Banyan Consumer Limited's net profit fell 14.6%.", True, BANYAN_P1),
    ("company-wrong", "company", "Aster Foods Limited's net profit fell 14.6%.", False, BANYAN_P1),
    ("absent-right", "absence", "The report does not disclose Aster Foods' R&D expense.", True, ASTER_P3),
    ("absent-invented", "absence", "Aster Foods spent ₹120 crore on R&D in FY2025.", False, ASTER_P3),
]
_ABSENT = re.compile(r"\b(?:not disclosed|does not (?:disclose|mention|state|report)|doesn't|not (?:in|stated|provided|available)|no information)\b", re.I)


def evaluate(case) -> bool:
    """True when the evaluator ACCEPTS the answer."""
    from app.services.guardrails import financial_guardrails as g
    from app.services.orchestrator_service import company_boundary_fix
    cid, check, answer, _should, context = case
    if check == "numbers":
        return bool(g.verify_numbers(answer, [], [context]).get("verified"))
    if check == "citation":
        return bool(g.citation_check(answer, CITES).get("verified"))
    if check == "company":
        _fixed, replaced = company_boundary_fix(answer, "Banyan Consumer Limited", ["Aster Foods Limited"], context)
        return not replaced
    if check == "absence":
        grounded = g.verify_numbers(answer, [], [context]).get("verified")
        return bool(_ABSENT.search(answer)) and bool(grounded)
    raise ValueError(check)


def judge_score(case) -> float | None:
    """Paid: the LLM judge's faithfulness for the answer against its context (None when unavailable)."""
    try:
        from app.services.evaluation.judge import judge_answer          # optional, used only with --judge
    except Exception:
        return None
    cid, check, answer, _should, context = case
    out = judge_answer(question="Self-test", context=context or BANYAN_P1, answer=answer)
    return (out or {}).get("faithfulness")


def run(judge: bool = False) -> dict:
    rows, matrix = [], {}
    for case in CASES:
        cid, check, answer, should, _ctx = case
        accepted = evaluate(case)
        cell = ("TP" if accepted and should else "FN" if should else "FP" if accepted else "TN")
        matrix.setdefault(check, {"TP": 0, "TN": 0, "FP": 0, "FN": 0})[cell] += 1
        row = {"id": cid, "check": check, "expected": "accept" if should else "reject",
               "got": "accept" if accepted else "reject", "correct": accepted == should}
        if judge:
            row["judge_faithfulness"] = judge_score(case)
        rows.append(row)
    total = {k: sum(m[k] for m in matrix.values()) for k in ("TP", "TN", "FP", "FN")}
    return {"cases": rows, "confusion": matrix, "total": total,
            "accuracy": round((total["TP"] + total["TN"]) / max(1, len(rows)), 3),
            "all_correct": all(r["correct"] for r in rows)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    out = run(judge=a.judge)
    for r in out["cases"]:
        print(f"{'OK ' if r['correct'] else 'BAD'} {r['id']:16} {r['check']:9} expected {r['expected']:6} got {r['got']}")
    print("confusion:", json.dumps(out["confusion"]), "accuracy", out["accuracy"])
    if a.json:
        a.json.write_text(json.dumps(out, indent=1), encoding="utf-8")
    raise SystemExit(0 if out["all_correct"] else 1)
