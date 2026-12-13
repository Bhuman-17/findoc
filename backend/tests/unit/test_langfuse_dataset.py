import json
from pathlib import Path


def test_findoc_financial_eval_dataset_has_expected_coverage():
    root = Path(__file__).resolve().parents[3]
    items = json.loads((root / "evaluation" / "datasets" / "findoc_financial_eval.json").read_text(encoding="utf-8"))
    assert len(items) == 30
    categories = {x.get("metadata", {}).get("category") for x in items}
    for required in {"chat", "sql", "rag", "hybrid", "mcp", "handoff", "guardrail", "document_scope"}:
        assert required in categories
