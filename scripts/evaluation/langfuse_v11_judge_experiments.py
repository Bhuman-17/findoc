"""Publish the v1.1 OpenAI-direct judge runs (saved per-case files) as Langfuse experiments v1.1-openai-slo-judge-50
and v1.1-openai-slo-heldout-10. Replay only: saved answers and saved judge scores, same formulas as
langfuse_dataset_runs.slo_scores. Dry run by default.

  python scripts/evaluation/langfuse_v11_judge_experiments.py --dev .findoc/eval/judge_cases.dev.v11.json --heldout .findoc/eval/judge_cases.heldout.v11.json [--apply]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import langfuse_experiments_v4 as v4                       # noqa: E402
from langfuse_dataset_runs import ROOT, read, slo_scores   # noqa: E402


def plans(dev_rows, heldout_rows):
    judge = read(ROOT / "evaluation/datasets/judge_set.v2.json")["items"]
    out = []
    for dataset, split, rows, count in (("findoc-slo-judge-50", "dev", dev_rows, 50), ("findoc-slo-heldout-10", "heldout", heldout_rows, 10)):
        cases = [c for c in judge if c["split"] == split]
        by_id = {r["id"]: r for r in rows}
        if len(cases) != count or set(by_id) != {c["id"] for c in cases}:
            raise ValueError(f"{dataset}: expected exactly {count} matching case IDs")
        out.append((dataset, [(c["id"], c["question"], c.get("reference_answer"), by_id[c["id"]], slo_scores(by_id[c["id"]])) for c in cases]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dev", type=Path, required=True)
    ap.add_argument("--heldout", type=Path, required=True)
    ap.add_argument("--apply", action="store_true")
    # Defaults reproduce the published v1.1 (21 Nov, gpt-5-mini) experiments; later runs pass their own labels.
    ap.add_argument("--prefix", default="v1.1-openai-")
    ap.add_argument("--commit", default="91e35f5/aff535f")
    ap.add_argument("--model", default="gpt-5-mini")
    ap.add_argument("--when", default="", help="run time label for both files (default: the v1.1 times)")
    ap.add_argument("--description", default="v1.1 judge run on OpenAI direct via the deployed API, replayed into Langfuse v4")
    a = ap.parse_args()
    p = plans(read(a.dev), read(a.heldout))
    summary = {d: v4.averages(e) for d, e in p}
    v4.RUN_PREFIX, v4.COMMIT, v4.MODEL = a.prefix, a.commit, a.model
    v4.PROVIDER, v4.DESCRIPTION = "openai-direct", a.description
    v4.SOURCES = {"findoc-slo-judge-50": ("NIIT FINDOC Capstone/.findoc/eval/judge_cases.dev.v11.json", "2026-11-21 00:30 IST"),
                  "findoc-slo-heldout-10": ("NIIT FINDOC Capstone/.findoc/eval/judge_cases.heldout.v11.json", "2026-11-21 00:55 IST")}
    if a.when:
        v4.SOURCES = {"findoc-slo-judge-50": ("NIIT FINDOC Capstone/" + a.dev.as_posix(), a.when),
                      "findoc-slo-heldout-10": ("NIIT FINDOC Capstone/" + a.heldout.as_posix(), a.when)}
    for d, values in summary.items():
        print(v4.run_name(d), values)
    if not a.apply:
        return
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    from langfuse import Langfuse
    client = Langfuse()
    try:
        import langfuse_experiments_v4 as mod
        original = mod.publish
        print(original(client, p, summary))
    finally:
        client.shutdown()


if __name__ == "__main__":
    main()
