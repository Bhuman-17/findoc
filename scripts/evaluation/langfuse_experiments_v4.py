"""Publish saved evaluation results as Langfuse v4 experiments (replay only; no application or model calls).

Langfuse Cloud removed the v3 dataset-run API (`POST /dataset-run-items`) on 19 Nov 2026. The supported
replacement is the SDK experiment runner, so each saved case is replayed through `run_experiment`: the task
returns the saved answer and the evaluators return the saved per-case scores. Nothing is re-generated or
re-judged, and no score is invented. Case files and score formulas come from `langfuse_dataset_runs.prepare`.

    python scripts/evaluation/langfuse_experiments_v4.py --runs ../FinDoc-eval-runs --dry-run
    python scripts/evaluation/langfuse_experiments_v4.py --runs ../FinDoc-eval-runs        # publish
"""
from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from langfuse_dataset_runs import ROOT, prepare, read  # noqa: E402

# Score names shown in Langfuse (left: name used by prepare/slo_report).
NAMES = {"faithfulness": "faithfulness", "relevance": "answer_relevance", "precision": "context_precision",
         "recall": "context_recall", "judge_confidence": "judge_score", "pass": "pass",
         "latency_s": "latency_s", "route_correct": "route_correct"}
SOURCES = {"findoc-golden-50-v2": ("golden50-20261115-175349/records.json", "2026-11-15 17:53 IST"),
           "findoc-slo-judge-50": ("final-slo/judge_cases.dev.json", "2026-11-15 18:08 IST"),
           "findoc-slo-heldout-10": ("final-slo/judge_cases.heldout.json", "2026-11-15 18:08 IST")}
COMMIT = "585777d"   # code under test when final-slo and golden50-20261115-175349 ran
RUN_PREFIX = "v1.0-azure-"
PROVIDER = "azure-foundry"
MODEL = "gpt-5-mini"   # model under test in the replayed run (15 Nov / 21 Nov runs: gpt-5-mini; v1.4.2+: gpt-5.4-mini)
DESCRIPTION = "Saved Azure/Foundry evaluation replayed into Langfuse v4"


def run_name(dataset: str) -> str:
    return RUN_PREFIX + dataset.removeprefix("findoc-")


def averages(entries) -> dict[str, float]:
    values: dict[str, list[float]] = {}
    for *_, scores in entries:
        for name, value in scores.items():
            values.setdefault(NAMES[name], []).append(float(value))
    return {name: round(statistics.mean(v), 4) for name, v in values.items()}


def pick_items(items, case_ids):
    """One Langfuse item per case. A dataset may hold the same case twice (see 07_Evaluation_and_Langfuse.md);
    the original uploader's uuid item is preferred over the later 'dataset:case' duplicate."""
    chosen = {}
    for item in items:
        case = (item.metadata or {}).get("case_id")
        if case in case_ids and (case not in chosen or ":" in chosen[case].id and ":" not in item.id):
            chosen[case] = item
    missing = set(case_ids) - set(chosen)
    if missing:
        raise ValueError(f"Langfuse items missing for cases: {sorted(missing)[:5]}")
    return [chosen[c] for c in case_ids]


def publish(client, plans, summary: dict[str, dict]):
    from langfuse.experiment import Evaluation
    out = {}
    for dataset, entries in plans:
        saved = {case: (row, scores) for case, _inp, _exp, row, scores in entries}
        items = pick_items(client.get_dataset(dataset).items, [e[0] for e in entries])

        def task(*, item, **_):
            case = item.metadata["case_id"]
            row = saved[case][0]
            return {"case_id": case, "answer": row.get("answer", ""), "route": row.get("route")}

        def evaluator(*, output, **_):
            return [Evaluation(name=NAMES[k], value=float(v), comment="saved score (replayed, not re-judged)")
                    for k, v in saved[output["case_id"]][1].items()]

        def run_mean(*, item_results, **_):
            return [Evaluation(name="avg_" + k, value=v) for k, v in averages(entries).items()]

        source, when = SOURCES[dataset]
        meta = {"model": MODEL, "provider": PROVIDER, "original_run": when, "commit": COMMIT,
                "source_file": "FinDoc-eval-runs/" + source, "replayed": "true",
                "slo_summary": ", ".join(f"{k}={v}" for k, v in summary[dataset].items())}
        client.run_experiment(name=run_name(dataset), run_name=run_name(dataset), data=items, task=task,
                              evaluators=[evaluator], run_evaluators=[run_mean], max_concurrency=5,
                              description=DESCRIPTION, metadata=meta)
        out[dataset] = len(items)
    client.flush()
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", required=True, help="folder holding the saved evaluation runs")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    base = Path(args.runs)
    plans = prepare(*(read(base / SOURCES[d][0]) for d in SOURCES))
    summary = {dataset: averages(entries) for dataset, entries in plans}
    for dataset, values in summary.items():
        print(f"{run_name(dataset)}: {values}")
    if args.dry_run:
        return
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    from langfuse import Langfuse
    client = Langfuse()   # LANGFUSE_* settings, never printed
    try:
        print(publish(client, plans, summary))
    finally:
        client.shutdown()


if __name__ == "__main__":
    main()
