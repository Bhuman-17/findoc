"""Read every FinDoc SLO back FROM LANGFUSE and print the 19-row table (Markdown). Read-only; no model calls.

Each value is the run-level (experiment) score stored in Langfuse, read with GET /api/public/v3/scores and matched to its
experiment id from GET /api/public/experiments (the v3 dataset-run and v2 score APIs were removed on 16 Nov 2026).
Targets and status come from evaluation/slo_config.yaml. Exit code 1 if any row has no value.

  python scripts/evaluation/langfuse_slo_table.py [--markdown out.md]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

# SLO key -> (run-level score name, dataset, experiment, measured on)
ROWS = {
    "faithfulness": ("avg_faithfulness", "findoc-slo-judge-50", "v1.1-openai-slo-judge-50", "21 Nov · OpenAI direct"),
    "answer_relevance": ("avg_answer_relevance", "findoc-slo-judge-50", "v1.1-openai-slo-judge-50", "21 Nov · OpenAI direct"),
    "context_precision": ("avg_context_precision", "findoc-slo-judge-50", "v1.1-openai-slo-judge-50", "21 Nov · OpenAI direct"),
    "latency": ("first_text_p50_s", "findoc-first-text-10", "v1.0-azure-first-text", "15 Nov · Azure"),
    "accuracy": ("accuracy", "findoc-capstone-50", "v1.0-azure-capstone-50", "15 Nov · Azure"),
    "recall": ("avg_context_recall", "findoc-slo-judge-50", "v1.1-openai-slo-judge-50", "21 Nov · OpenAI direct"),
    "llm_judge_confidence": ("avg_judge_score", "findoc-slo-judge-50", "v1.1-openai-slo-judge-50", "21 Nov · OpenAI direct"),
    "task_success_rate": ("task_success_rate", "findoc-chat-eval-57", "v1.0-azure-chat-eval-57", "15 Nov · Azure"),
    "sql_correctness": ("sql_correctness", "findoc-capstone-50", "v1.0-azure-capstone-50", "15 Nov · Azure"),
    "source_attribution": ("source_attribution", "findoc-capstone-50", "v1.0-azure-capstone-50", "15 Nov · Azure"),
    "critical_misclassification": ("critical_misclassification", "findoc-capstone-50", "v1.0-azure-capstone-50", "15 Nov · Azure"),
    "escalation_recall": ("escalation_recall", "findoc-capstone-50", "v1.0-azure-capstone-50", "15 Nov · Azure"),
    "unauthorized_data_access_violations": ("unauthorized_data_access_violations", "findoc-security-tests", "v1.1-security-tests", "22 Nov · offline tests"),
    "guardrail_effectiveness": ("guardrail_effectiveness", "findoc-chat-eval-57", "v1.0-azure-chat-eval-57", "15 Nov · Azure"),
    "query_routing_accuracy": ("query_routing_accuracy", "findoc-chat-eval-57", "v1.0-azure-chat-eval-57", "15 Nov · Azure"),
    "risk_classification_accuracy": ("risk_classification_accuracy", "findoc-capstone-50", "v1.0-azure-capstone-50", "15 Nov · Azure"),
    "refusal_correctness": ("refusal_correctness", "findoc-negative-edge-v1", "v1.1-openai-negative-edge", "21 Nov · OpenAI direct"),
    "hallucinated_number_rate": ("hallucinated_number_rate", "findoc-negative-edge-v1", "v1.1-openai-negative-edge", "21 Nov · OpenAI direct"),
    "mixed_intent_routing_accuracy": ("mixed_intent_routing_accuracy", "findoc-negative-edge-v1", "v1.1-openai-negative-edge", "21 Nov · OpenAI direct"),
}


def _get(path: str) -> dict:
    host = (os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or "https://cloud.langfuse.com").rstrip("/")
    auth = base64.b64encode(f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()).decode()
    req = urllib.request.Request(host + path, headers={"Authorization": "Basic " + auth})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


def read_values() -> dict[str, float | None]:
    exps = {e["name"]: e["id"] for e in _get("/api/public/experiments?fromStartTime=2026-11-01T00:00:00Z")["data"]}
    out = {}
    for key, (score, _ds, exp, _when) in ROWS.items():
        eid = exps.get(exp)
        data = _get(f"/api/public/v3/scores?fromTimestamp=2026-11-01T00:00:00Z&limit=100&name={score}&fields=core,subject")["data"]
        hits = [d for d in data if (d.get("subject") or {}).get("id") == eid]
        out[key] = float(hits[0]["value"]) if hits else None
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--markdown", type=Path)
    a = ap.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    from app.services import slo_config
    cfg = slo_config.by_key(slo_config.load())
    values = read_values()
    lines = ["| # | SLO | Langfuse score (run level) | Dataset | Experiment | Value | Target | Status | Measured |",
             "|---|---|---|---|---|---|---|---|---|"]
    missing = []
    for key, (score, ds, exp, when) in ROWS.items():
        c = cfg[key]
        target = c["parts"][0]["target"] if key == "latency" else c["target"]
        op = "<=" if key == "latency" else c["operator"]
        v = values[key]
        if v is None:
            missing.append(key)
        status = slo_config.status(op, v, target, c.get("kind", "ratio"))
        shown = "—" if v is None else (f"{v:.3f}" if c.get("kind") != "count" else f"{int(v)}")
        lines.append(f"| {c['number']} | {c['label']} | `{score}` | {ds} | {exp} | {shown} | {op} {target} | {status.replace('_', ' ')} | {when} |")
    text = "\n".join(lines)
    print(text)
    if a.markdown:
        a.markdown.write_text(text + "\n", encoding="utf-8")
    if missing:
        raise SystemExit(f"rows without a value: {missing}")


if __name__ == "__main__":
    main()
