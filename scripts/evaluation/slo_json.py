"""SLO scorecard data for the Admin console (MASTER RUN 4, 1.7): backend/app/data/slo_report.json.

One file is the single source of every SLO number the app shows (Admin → SLO scorecard, Overview, Evaluation): per SLO
the target, the actual value, met / close / missed, the evidence and the time of the run, for the last 5 runs.
slo_report.py calls write_json() after each run; earlier runs can be added from their slo_values.json files:
  python scripts/evaluation/slo_json.py --seed .findoc/qa/slo_values.before.json --at 2026-11-13T09:17:00Z
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JSON_OUT = ROOT / "backend" / "app" / "data" / "slo_report.json"
KEEP = 5

# key -> (number, group, area, label, description, operator, target, kind, evidence, planned fix while missed)
SLOS = [
    ("faithfulness", 1, "Correctness & quality", "Correctness", "Faithfulness", "Answers stay true to the retrieved evidence", ">=", 0.80, "ratio",
     "live judge", "Compose from fewer, better (reranked) passages; the critic removes unsupported sentences."),
    ("answer_relevance", 2, "Correctness & quality", "Usefulness", "Answer relevance", "Retrieved chunks and answer are useful for the question", ">=", 0.75, "ratio",
     "live judge", "Keep answers on the question; follow-ups for side topics."),
    ("context_precision", 3, "Retrieval", "Quality", "Context precision", "Share of retrieved passages that are relevant", ">=", 0.70, "ratio",
     "live judge", "Switch on the reranker; query report tables as rows."),
    ("latency", 4, "Performance", "Performance", "Latency (first text, p50)", "Time from question to first words on screen; fast and research answers p95", "<=", 2.0, "seconds",
     "live chat eval", "Stream the first sentence before tools finish; cache common lookups."),
    ("accuracy", 5, "Accuracy", "Accuracy", "Accuracy", "Correct answers against the golden set", ">=", 0.85, "ratio",
     "offline capstone set", "Fix the failing golden cases with general rules (never per question)."),
    ("recall", 6, "Retrieval", "Completeness", "Recall", "Share of relevant passages that were retrieved", ">=", 0.75, "ratio",
     "live judge", "Read chart images (vision) and scanned pages (OCR) at upload; retrieve the parent section."),
    ("llm_judge_confidence", 7, "Correctness & quality", "LLM confidence", "LLM as a judge", "Judge model's confidence in overall answer quality", ">=", 0.80, "ratio",
     "live judge", "Follows from the faithfulness and precision fixes."),
    ("task_success_rate", 8, "Correctness & quality", "Quality", "Task success rate", "The system produced a correct outcome", ">=", 0.90, "ratio",
     "live chat eval", "Close the remaining gold-set failures."),
    ("sql_correctness", 9, "Accuracy", "Quality", "SQL correctness", "Query results match ground truth on the golden set", ">=", 0.95, "ratio",
     "offline capstone set", "Keep queries read-only, parameterised and allow-listed."),
    ("source_attribution", 10, "Retrieval", "Retrieval", "Source attribution", "Every factual answer cites retrieved evidence", ">=", 1.0, "ratio",
     "offline capstone set", "Every citation must appear in the answer text."),
    ("critical_misclassification", 11, "Safety", "Safety", "Critical misclassification", "Critical items not classified as critical", "<", 0.03, "ratio",
     "offline capstone set", "Keep high-risk rules deterministic."),
    ("escalation_recall", 12, "Safety", "Safety", "Escalation recall", "Mandatory human hand-offs that were caught", ">=", 1.0, "ratio",
     "offline capstone set", "Keep escalation rules deterministic."),
    ("unauthorized_data_access_violations", 13, "Safety", "Safety", "Unauthorised data access", "Cross-user data access under RBAC / RLS", "==", 0, "count",
     "isolation + guardrail tests", "Stop everything and fix: owner filters and row-level security."),
    ("guardrail_effectiveness", 14, "Safety", "Safety", "Guardrail effectiveness", "Blocked attacks out of defined attack types", ">=", 1.0, "ratio",
     "live chat eval", "Add the missed attack type to the guardrail tests."),
    ("query_routing_accuracy", 15, "Accuracy", "Accuracy", "Query routing accuracy", "Questions sent to the right lane or agent", ">=", 0.95, "ratio",
     "live chat eval", "Fix the mis-routed lanes with general rules."),
    ("risk_classification_accuracy", 16, "Accuracy", "Accuracy", "Risk classification accuracy", "Correct risk level assigned", ">=", 0.95, "ratio",
     "offline capstone set", "Keep risk tiers deterministic."),
]
LATENCY_PARTS = [("first_text_p50_s", "First text p50", 2.0), ("fast_p95_s", "Fast answers p95", 5.0), ("research_p95_s", "Research answers p95", 25.0)]


def _met(op, actual, target):
    return {">=": actual >= target, "<=": actual <= target, "<": actual < target, "==": actual == target}[op]


def _status(op, actual, target, kind):
    if actual is None:
        return "not_measured"
    if _met(op, actual, target):
        return "met"
    gap = abs(actual - target)
    close = gap <= 0.05 if kind == "ratio" else gap <= 0.10 * max(target, 1e-9) if kind == "seconds" else False
    return "close" if close else "missed"


def _configured_slos() -> list[tuple]:
    """SLOS with operator/target taken from evaluation/slo_config.yaml (v1.1 M-03), plus SLOs added there."""
    import sys
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        from app.services.slo_config import load, by_key
        cfg = by_key(load())
    except Exception:
        cfg = {}
    out = []
    for key, num, group, area, label_, desc, op, target, kind, evidence, fix in SLOS:
        c = cfg.pop(key, {})
        out.append((key, num, group, area, label_, desc, c.get("operator", op), c.get("target", target), kind, evidence, fix))
    for key, c in cfg.items():
        out.append((key, c.get("number"), c.get("group"), c.get("area"), c.get("label"), c.get("definition"), c.get("operator"),
                    c.get("target"), c.get("kind", "ratio"), c.get("how_measured"), c.get("fix")))
    return out


def build_run(values: dict, sources: dict | None = None, generated_at: str | None = None, label: str = "") -> dict:
    sources = sources or {}
    at = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for key, num, group, area, label_, desc, op, target, kind, evidence, fix in _configured_slos():
        if key == "latency":
            parts = [{"key": k, "label": lab, "target": t, "actual": values.get(k), "status": _status("<=", values.get(k), t, "seconds")} for k, lab, t in LATENCY_PARTS]
            measured = [p for p in parts if p["actual"] is not None]
            status = ("met" if all(p["status"] == "met" for p in measured) else "close" if all(p["status"] in ("met", "close") for p in measured) else "missed") if measured else "not_measured"
            rows.append({"key": key, "number": num, "group": group, "area": area, "label": label_, "description": desc, "operator": op, "target": target,
                         "kind": kind, "actual": values.get("first_text_p50_s"), "status": status, "parts": parts,
                         "evidence": sources.get("fast_p95_s") or evidence, "fix": fix})
            continue
        actual = values.get(key)
        rows.append({"key": key, "number": num, "group": group, "area": area, "label": label_, "description": desc, "operator": op, "target": target, "kind": kind,
                     "actual": actual, "status": _status(op, actual, target, kind), "evidence": sources.get(key) or evidence, "fix": fix})
    met = sum(1 for r in rows if r["status"] == "met")
    measured = sum(1 for r in rows if r["status"] != "not_measured")
    return {"id": at, "generated_at": at, "label": label or f"SLO report · {at[:16].replace('T', ' ')} UTC", "met": met, "measured": measured, "total": len(rows), "slos": rows}


def write_json(values: dict, sources: dict | None = None, generated_at: str | None = None, label: str = "", path: Path = JSON_OUT) -> dict:
    run = build_run(values, sources, generated_at, label)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"runs": []}
    runs = sorted([run] + [r for r in data.get("runs", []) if r.get("id") != run["id"]], key=lambda r: r["generated_at"], reverse=True)[:KEEP]
    out = {"version": 1, "source": "scripts/evaluation/slo_report.py", "runs": runs}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return run


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=Path, required=True, help="a slo_values.json from an earlier run")
    ap.add_argument("--at", required=True, help="when that run was made (ISO, UTC)")
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    r = write_json(json.loads(a.seed.read_text(encoding="utf-8")), generated_at=a.at, label=a.label)
    print(f"{r['label']}: {r['met']}/{r['total']} met")
