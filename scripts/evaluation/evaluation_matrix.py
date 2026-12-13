"""Print the evaluation matrix (mentor M-08) as Markdown from evaluation/slo_config.yaml + the latest stored run.

Columns: # · metric · definition · how measured · dataset(s) · target · why this target · current score (status) · Langfuse
score name. Extra measured values (e.g. the v1.1 negative/edge run) can be merged with --extra values.json.

  python scripts/evaluation/evaluation_matrix.py [--extra .findoc/eval/v11_values.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def fmt(value, kind):
    if value is None:
        return "not measured"
    if kind == "ratio":
        return f"{value * 100:.1f}%"
    if kind == "seconds":
        return f"{value:.2f} s"
    return str(value)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra", type=Path)
    a = ap.parse_args()
    from app.services import slo_config
    report = json.loads((ROOT / "backend" / "app" / "data" / "slo_report.json").read_text(encoding="utf-8"))
    extra = json.loads(a.extra.read_text(encoding="utf-8")) if a.extra else {}
    cfg = slo_config.load()
    run = slo_config.evaluate(report, cfg)["runs"][0]
    rows = {r["key"]: r for r in run["slos"]}
    band = cfg.get("close_band") or {}
    print(f"Config `{cfg['version']}` · stored run `{run['label']}`\n")
    print("| # | Metric | Definition | How measured | Dataset(s) | Target | Why this target | Current (status) | Langfuse score |")
    print("|---|---|---|---|---|---|---|---|---|")
    for s in cfg["slos"]:
        r = rows.get(s["key"], {})
        actual = extra.get(s["key"], r.get("actual"))
        status = slo_config.status(s["operator"], actual, s["target"], s.get("kind", "ratio"), band) if s["key"] in extra else r.get("status", "not_measured")
        target = f"{s['operator']} {fmt(s['target'], s.get('kind'))}"
        why = " ".join(str(s.get("justification") or "").split())
        print(f"| {s['number']} | {s['label']} | {s['definition']} | `{s['how_measured']}` | {', '.join(s['datasets'])} | {target} | {why} | "
              f"{fmt(actual, s.get('kind'))} ({status.replace('_', ' ')}) | `{s['langfuse_score']}` |")


if __name__ == "__main__":
    main()
