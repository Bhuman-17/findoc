from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from app.core.settings import PROJECT_ROOT, settings
from app.services.rag_service import rag_service
from app.services.router_service import query_router
from app.services.sql_service import financial_sql

DATA = PROJECT_ROOT / "evaluation" / "datasets"
REPORT = PROJECT_ROOT / "evaluation" / "latest_report.json"


def evaluate_routing() -> dict[str, Any]:
    items = json.loads((DATA / "routing_gold.json").read_text(encoding="utf-8"))
    cases = []
    for item in items:
        decision = query_router.route(item["question"])
        cases.append({
            "question": item["question"],
            "expected": item["route"],
            "actual": decision.route,
            "pass": decision.route == item["route"],
            "confidence": decision.confidence,
        })
    value = sum(c["pass"] for c in cases) / len(cases) if cases else 0.0
    return {"metric": "routing_accuracy", "value": value, "target": settings.slo_routing_accuracy, "pass": value >= settings.slo_routing_accuracy, "cases": cases}


def evaluate_retrieval_hit5() -> dict[str, Any]:
    items = json.loads((DATA / "retrieval_gold.json").read_text(encoding="utf-8"))
    cases = []
    for item in items:
        chunks = rag_service.retrieve(item["question"], "TechVision Corporation", 2024, None, top_k=5)
        text = "\n".join(c.text.lower() for c in chunks)
        hit = any(str(term).lower() in text for term in item["expected_terms"])
        cases.append({"question": item["question"], "hit": hit, "retrieved": len(chunks)})
    value = sum(c["hit"] for c in cases) / len(cases) if cases else 0.0
    return {"metric": "retrieval_hit_at_5", "value": value, "target": settings.slo_retrieval_hit5, "pass": value >= settings.slo_retrieval_hit5, "cases": cases}


def evaluate_numerical_correctness() -> dict[str, Any]:
    items = json.loads((DATA / "numerical_gold.json").read_text(encoding="utf-8"))
    cases = []
    for item in items:
        result = financial_sql.deterministic(item["question"], "TechVision Corporation", None)
        actual = None
        if result:
            for e in result.evidence:
                if e.get("metric") == item["metric"] and e.get("period") == item["period"]:
                    actual = e.get("raw_value")
                    break
        ok = actual is not None and math.isclose(float(actual), float(item["expected"]), rel_tol=1e-6, abs_tol=1e-6)
        cases.append({"question": item["question"], "expected": item["expected"], "actual": actual, "pass": ok})
    value = sum(c["pass"] for c in cases) / len(cases) if cases else 0.0
    return {"metric": "numerical_correctness", "value": value, "target": settings.slo_numerical_correctness, "pass": value >= settings.slo_numerical_correctness, "cases": cases}


def configured_targets() -> dict[str, float]:
    return {
        "routing_accuracy": settings.slo_routing_accuracy,
        "retrieval_hit_at_5": settings.slo_retrieval_hit5,
        "numerical_correctness": settings.slo_numerical_correctness,
        "faithfulness": settings.slo_faithfulness,
        "answer_relevance": settings.slo_answer_relevance,
        "citation_completeness": settings.slo_citation_completeness,
    }


def _slo_routing() -> dict[str, Any]:
    from app.api.admin_v1 import load_slo
    runs = load_slo().get("runs") or []
    row = next((r for r in (runs[0]["slos"] if runs else []) if r["key"] == "query_routing_accuracy"), None)
    if not row or row.get("actual") is None:
        return {"value": None, "source": "slo_report.json", "note": "No SLO run recorded yet."}
    return {"value": row["actual"], "target": row["target"], "status": row["status"], "source": "slo_report.json",
            "generated_at": runs[0]["generated_at"], "evidence": row.get("evidence")}


def evaluation_summary() -> dict[str, Any]:
    """Fast dashboard summary. Expensive live judge/RAGAS runs are explicit via RUN_EVALUATION.bat."""
    gold_path = DATA / "findoc_financial_eval.json"
    gold_count = 0
    if gold_path.exists():
        try:
            gold_count = len(json.loads(gold_path.read_text(encoding="utf-8")))
        except Exception:
            gold_count = 0
    summary: dict[str, Any] = {
        "targets": configured_targets(),
        # One routing figure everywhere (MASTER RUN 4): the latest SLO run, not a separate offline sample.
        "routing": _slo_routing(),
        "dataset": {
            "name": "findoc_financial_eval",
            "items": gold_count,
            "purpose": "Golden evaluation set for RAG, SQL, Hybrid, MCP, Guardrails, Handoff and document-scoped analysis",
        },
    }
    if REPORT.exists():
        try:
            summary["latest_full_report"] = json.loads(REPORT.read_text(encoding="utf-8"))
        except Exception:
            pass
    return summary
