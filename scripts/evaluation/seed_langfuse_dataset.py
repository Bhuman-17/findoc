from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.langfuse_service import sync_dataset


def _sync(path: Path, dataset_name: str, description: str, version: str) -> dict:
    cases = json.loads(path.read_text(encoding="utf-8"))
    payload = []
    for case in cases:
        payload.append({
            "id": case["id"],
            "question": case["question"],
            "expected_output": case["expected"],
            "metadata": case.get("metadata", {}) or {
                "category": case.get("category"),
                "document": case.get("document"),
                "documents": case.get("documents"),
            },
        })
    return sync_dataset(
        dataset_name,
        description,
        payload,
        metadata={"system": "FinDoc Analyzer", "course": "Course 3 RAG", "purpose": "capstone evaluation", "version": version},
    )


def main() -> None:
    jobs = [
        (
            ROOT / "evaluation" / "datasets" / "findoc_financial_eval.json",
            "findoc_financial_eval",
            "FinDoc Analyzer golden evaluation set: RAG, SQL, hybrid, MCP, guardrails, handoff and document-scoped analysis.",
            "1.0",
        ),
        (
            ROOT / "evaluation" / "datasets" / "enterprise_regression.json",
            "findoc_enterprise_regression",
            "Enterprise v3 regression set: large-report tables, native currency/period integrity, negative proof, deterministic calculations and cross-report isolation.",
            "3.0",
        ),
        (
            ROOT / "evaluation" / "datasets" / "findoc_master_eval_v63.json",
            "findoc_master_eval_v63",
            "FinDoc v6.3 master regression: correctness, report RAG, calculations, comparisons, research, multimodal, live MCP, SEC, gold/FX, guardrails, context, citations, handoff and voice UX.",
            "6.3",
        ),
    ]
    for path, name, description, version in jobs:
        result = _sync(path, name, description, version)
        if not result.get("synced"):
            raise SystemExit(f"Langfuse dataset sync failed for {name}: {result}")
        print(f"[OK] Langfuse dataset ready: {result['dataset']} ({result['items']} items)")


if __name__ == "__main__":
    main()
