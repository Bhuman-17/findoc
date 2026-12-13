"""One Langfuse roll-up of all 19 FinDoc SLOs: dataset findoc-slo-summary + experiment v1.1-slo-summary.

A roll-up, not new testing: every value is READ BACK from its source experiment in Langfuse
(scripts/evaluation/langfuse_slo_table.read_values) — never typed by hand. Each item names its source dataset and
experiment. Item scores: <slo key> = value, met = 1/0 against evaluation/slo_config.yaml. Run-level scores: all 19 SLO
keys, slos_met, slos_total, so the Experiments tab shows the whole scorecard as one row. No model calls. Dry run by default.

  python scripts/evaluation/langfuse_slo_summary.py [--apply]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

DATASET = "findoc-slo-summary"
EXPERIMENT = "v1.1-slo-summary"
DESCRIPTION = "Roll-up of all 19 FinDoc SLOs; each value copied from its source experiment (no new testing)"


def build(values: dict, cfg: dict):
    from langfuse_slo_table import ROWS
    from app.services import slo_config
    items, per, run = [], {}, {}
    for key, (score, ds, exp, when) in ROWS.items():
        c = cfg[key]
        target = c["parts"][0]["target"] if key == "latency" else c["target"]
        op = "<=" if key == "latency" else c["operator"]
        v = values.get(key)
        if v is None:
            raise SystemExit(f"STOP: no value in Langfuse for {key}; nothing published")
        met = slo_config.status(op, v, target, c.get("kind", "ratio")) == "met"
        items.append({"id": key, "name": c["label"], "definition": c["definition"], "target": target, "operator": op,
                      "source_dataset": ds, "source_experiment": exp, "source_score": score, "measured": when,
                      "number": c["number"]})
        per[key] = {"scores": {key: float(v), "met": 1.0 if met else 0.0},
                    "answer": f"{c['label']}: {v} ({op} {target}) — {'met' if met else 'not met'}; from {exp}", "route": None}
        run[key] = float(v)
    run["slos_met"] = float(sum(p["scores"]["met"] for p in per.values()))
    run["slos_total"] = float(len(per))
    return items, per, run


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    from app.services import slo_config
    from langfuse_slo_table import read_values
    values = read_values()
    items, per, run = build(values, slo_config.by_key(slo_config.load()))
    for i in items:
        print(f"{i['number']:>2} {i['id']:36} {per[i['id']]['scores'][i['id']]!s:8} met={int(per[i['id']]['scores']['met'])}  {i['source_experiment']}")
    print(f"slos_met={int(run['slos_met'])} slos_total={int(run['slos_total'])}")
    if not a.apply:
        return
    from langfuse import Langfuse
    from langfuse_slo_coverage import publish
    client = Langfuse()
    try:
        print(publish(client, DATASET, DESCRIPTION, items, per, run, EXPERIMENT,
                      {"rollup": "true", "sources": "v1.1-openai-slo-judge-50, v1.0-azure-capstone-50, v1.0-azure-chat-eval-57, "
                                                    "v1.0-azure-first-text, v1.1-security-tests, v1.1-openai-negative-edge"},
                      lambda i: {"slo": i["name"], "definition": i["definition"]},
                      lambda i: {"target": i["target"], "operator": i["operator"], "source_dataset": i["source_dataset"],
                                 "source_experiment": i["source_experiment"], "source_score": i["source_score"],
                                 "measured": i["measured"], "case_type": "summary"}))
    finally:
        client.shutdown()


if __name__ == "__main__":
    main()
