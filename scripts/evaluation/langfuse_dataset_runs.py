"""Replay saved evaluations only; no application/model calls.

CLI uploads when explicitly invoked. Tests inject a fake client. Item IDs are case
IDs as requested (use a project without conflicting case IDs across datasets).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from publish_golden50 import load, payload

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def indexed(rows):
    result = {row["id"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("Duplicate case IDs")
    return result


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Expected a finite numeric score")
    return float(value)


def slo_scores(row):
    faith, relevance = number(row["faithfulness"]), number(row["relevance"])
    refs, cited = set(row["references"]), set(row["cited"])
    basis = set(row.get("composer") or []) or cited
    # Same definitions as slo_report.reuse_judge. Undefined denominators are
    # omitted, not silently converted to zero or included in aggregate means.
    scores = {"faithfulness": faith, "relevance": relevance,
              "judge_confidence": (faith + relevance) / 2}
    if basis:
        scores["precision"] = len(basis & refs) / len(basis) if refs else 0.0
    if refs:
        scores["recall"] = len(cited & refs) / len(refs)
    for name in scores:
        if name in row:
            scores[name] = number(row[name])
        if not 0 <= scores[name] <= 1:
            raise ValueError("SLO scores must be between zero and one")
    return scores


def prepare(golden, slo, heldout):
    gold_cases = payload(load())  # Reuse the existing golden uploader contract.
    judge = read(ROOT / "evaluation/datasets/judge_set.v2.json")["items"]
    plans = []
    groups = [("findoc-golden-50-v2", gold_cases, golden, 50),
              ("findoc-slo-judge-50", [c for c in judge if c["split"] == "dev"], slo, 50),
              ("findoc-slo-heldout-10", [c for c in judge if c["split"] == "heldout"], heldout, 10)]
    for dataset, cases, rows, count in groups:
        results = indexed(rows)
        if len(cases) != count or set(results) != set(indexed(cases)):
            raise ValueError(f"{dataset}: expected exactly {count} matching case IDs")
        entries = []
        for case in cases:
            row = results[case["id"]]
            if dataset == "findoc-golden-50-v2":
                want, got = case["expected_output"].get("route"), row.get("route")
                correct = want == "any" or want == got or {want, got} == {"research", "fast_lane"}
                if not isinstance(row["passed"], bool):
                    raise ValueError("passed must be boolean")
                scores = {"pass": int(row["passed"]), "latency_s": number(row["latency_s"]),
                          "route_correct": int(correct)}
                if scores["latency_s"] < 0:
                    raise ValueError("Negative latency")
                inp, expected = case["question"], case["expected_output"]
            else:
                scores = slo_scores(row)
                inp = {k: v for k, v in case.items() if k not in
                       {"reference_answer", "required_terms", "reference_sql", "required_checks"}}
                expected = {k: case[k] for k in ("reference_answer", "required_terms", "reference_sql", "required_checks") if k in case}
            entries.append((case["id"], inp, expected, row, scores))
        plans.append((dataset, entries))
    return plans


def publish(client, plans, run_name):
    counts = {}
    for dataset, entries in plans:
        # create_dataset is an upsert in the installed SDK/API.
        client.create_dataset(name=dataset, metadata={"source": "saved-step4-results"})
        for case_id, inp, expected, row, scores in entries:
            item_id = f"{dataset}:{case_id}"     # Langfuse item ids are global; case ids repeat across datasets
            client.create_dataset_item(id=item_id, dataset_name=dataset, input=inp,
                                       expected_output=expected, metadata={"case_id": case_id})
            key = f"findoc:{dataset}:{run_name}:{case_id}"
            trace_id = row.get("trace_id")
            if not trace_id:
                trace_id = uuid5(NAMESPACE_URL, key).hex
                observation = client.start_observation(name="saved-evaluation", as_type="span",
                    trace_context={"trace_id": trace_id}, input=inp,
                    output=row.get("answer", ""), metadata={"replayed": True, "case_id": case_id})
                # Root observation I/O is authoritative in SDK v4+. The removed
                # span.update_trace API is neither needed nor available there.
                observation.end()
            client.api.dataset_run_items.create(
                run_name=run_name, dataset_item_id=item_id, trace_id=trace_id,
                metadata={"source": "saved-step4-results"})
            for name, value in scores.items():
                client.create_score(trace_id=trace_id, name=name, value=value, data_type="NUMERIC",
                                    score_id=str(uuid5(NAMESPACE_URL, f"{key}:{name}")))
        counts[dataset] = len(entries)
    client.flush()
    for dataset, count in counts.items():
        print(f"{dataset}: run={run_name}, linked={count}")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("golden", "slo", "heldout", "run-name"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    plans = prepare(read(args.golden), read(args.slo), read(args.heldout))
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    from langfuse import Langfuse
    client = Langfuse()  # LANGFUSE_* settings, never printed.
    try:
        publish(client, plans, args.run_name)
    finally:
        client.shutdown()


if __name__ == "__main__":
    main()

