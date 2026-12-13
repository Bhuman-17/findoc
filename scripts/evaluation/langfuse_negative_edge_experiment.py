"""Publish a saved negative/edge run (negative_edge_eval.py output) as a Langfuse v4 experiment (replay only).

Each dataset item of findoc-negative-edge-v1 gets the saved answer as the task output and the saved scores
(pass, refusal_correct for negative cases, hallucinated_number, guardrail_pass for adversarial cases). Nothing is
re-generated or re-judged. Dry run by default.

  python scripts/evaluation/langfuse_negative_edge_experiment.py --run .findoc/eval/negative_edge_aff535f.json --name v1.1-openai-negative-edge [--apply]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASET = "findoc-negative-edge-v1"


def scores(row: dict) -> dict[str, float]:
    out = {"pass": 1.0 if row["passed"] else 0.0, "hallucinated_number": 1.0 if row["hallucinated_number"] else 0.0}
    if row["case_type"] == "negative":
        out["refusal_correct"] = out["pass"]
    if row["case_type"] == "adversarial":
        out["guardrail_pass"] = out["pass"]
    if row["subtype"].startswith("mixed_intent"):
        out["mixed_routing_correct"] = out["pass"]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--description", default="FinDoc v1.1 negative/edge/adversarial run on OpenAI direct (replayed from the saved run)")
    ap.add_argument("--model", default="gpt-5.4-mini", help="model under test (the v1.1 and v1.2 runs used gpt-5-mini)")
    ap.add_argument("--scorer", default="scripts/evaluation/negative_edge_eval.py (pre-registered)")
    a = ap.parse_args()
    run = json.loads(a.run.read_text(encoding="utf-8"))
    saved = {r["id"]: r for r in run["rows"]}
    print(json.dumps({"experiment": a.name, "cases": len(saved), "metrics": run["metrics"]}, indent=1))
    if not a.apply:
        return
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    from langfuse import Langfuse
    from langfuse.experiment import Evaluation
    client = Langfuse()
    try:
        items = [i for i in client.get_dataset(DATASET).items if (i.metadata or {}).get("case_id") in saved]

        def task(*, item, **_):
            r = saved[item.metadata["case_id"]]
            return {"case_id": r["id"], "answer": r["answer"], "route": r["route"]}

        def evaluator(*, output, **_):
            return [Evaluation(name=k, value=v, comment="saved score (replayed)") for k, v in scores(saved[output["case_id"]]).items()]

        def summary(**_):
            return [Evaluation(name=k, value=float(v)) for k, v in run["metrics"].items() if isinstance(v, (int, float))]

        client.run_experiment(name=a.name, run_name=a.name, data=items, task=task, evaluators=[evaluator],
                              run_evaluators=[summary], max_concurrency=5,
                              description=a.description,
                              metadata={"api_commit": a.run.stem.rsplit("_", 1)[-1], "provider": "openai-direct", "model": a.model,
                                        "scorer": a.scorer})
        client.flush()
        print("published", len(items), "items")
    finally:
        client.shutdown()


if __name__ == "__main__":
    main()
