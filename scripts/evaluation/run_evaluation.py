from __future__ import annotations

import json
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.settings import settings
from app.services.evaluation import evaluate_numerical_correctness, evaluate_retrieval_hit5, evaluate_routing
from app.services.evaluation.llm_judge import evaluate_answer
from app.services.langfuse_service import sync_dataset
from app.services.rag_service import rag_service


def live_quality() -> dict:
    questions = [
        "Explain the key cybersecurity risks in the annual report.",
        "What is management's FY2025 revenue outlook?",
        "Summarize the foreign exchange risk disclosure.",
    ]
    cases = []
    for idx, q in enumerate(questions, start=1):
        result = rag_service.answer(q, "TechVision Corporation", 2024)
        context = "\n\n".join(f"[{c['citation_id']}] {c.get('excerpt','')}" for c in result["citations"])
        judge = evaluate_answer(f"eval-local-{idx}", q, context, result["answer"], {"verified": True}, False)
        cited = bool(result["citations"]) and any(f"[{c['citation_id']}]" in result["answer"] for c in result["citations"])
        cases.append({
            "question": q,
            "faithfulness": judge.faithfulness,
            "answer_relevance": judge.answer_relevance,
            "citation_complete": cited,
        })
    return {
        "faithfulness": mean(c["faithfulness"] for c in cases),
        "answer_relevance": mean(c["answer_relevance"] for c in cases),
        "citation_completeness": mean(1.0 if c["citation_complete"] else 0.0 for c in cases),
        "cases": cases,
    }


def main() -> None:
    routing = evaluate_routing()
    retrieval = evaluate_retrieval_hit5()
    numerical = evaluate_numerical_correctness()
    quality = live_quality()

    report = {
        "routing_accuracy": {**routing, "target": settings.slo_routing_accuracy},
        "retrieval_hit_at_5": {**retrieval, "target": settings.slo_retrieval_hit5},
        "numerical_correctness": {**numerical, "target": settings.slo_numerical_correctness},
        "faithfulness": {"value": quality["faithfulness"], "target": settings.slo_faithfulness, "pass": quality["faithfulness"] >= settings.slo_faithfulness},
        "answer_relevance": {"value": quality["answer_relevance"], "target": settings.slo_answer_relevance, "pass": quality["answer_relevance"] >= settings.slo_answer_relevance},
        "citation_completeness": {"value": quality["citation_completeness"], "target": settings.slo_citation_completeness, "pass": quality["citation_completeness"] >= settings.slo_citation_completeness},
        "quality_cases": quality["cases"],
    }
    (ROOT / "evaluation" / "latest_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Course S9: keep the full FinDoc golden set synchronized in Langfuse.
    items = json.loads((ROOT / "evaluation" / "datasets" / "findoc_financial_eval.json").read_text(encoding="utf-8"))
    report["langfuse_dataset"] = sync_dataset(
        "findoc_financial_eval",
        "FinDoc golden evaluation set: RAG, SQL, Hybrid, MCP, Guardrails, Handoff and document-scoped analysis",
        [{
            "id": x["id"],
            "question": x["question"],
            "expected_output": x["expected"],
            "metadata": x.get("metadata", {}),
        } for x in items],
        metadata={"course": "Course 3", "system": "FinDoc Analyzer", "version": "1.0"},
    )

    # RAGAS is installed as part of the quality extra. We report availability here;
    # the primary grading metrics remain deterministic + Langfuse LLM-as-a-Judge.
    try:
        import ragas  # noqa: F401
        report["ragas"] = {"installed": True, "note": "RAGAS package available for extended offline experiments."}
    except Exception as exc:
        report["ragas"] = {"installed": False, "error": str(exc)}

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
