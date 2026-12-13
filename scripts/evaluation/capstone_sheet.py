"""FINAL RUN step 5: the capstone SLO sheet from the latest run in backend/app/data/slo_report.json (no other source).

Writes docs/reports/06b_SLO_Capstone_Sheet.md: S.No | SLO metric | Category | Description | Expected Target | Achieved Value |
PASS/FAIL | Evidence (dataset + case count + run id). 16 rows in the capstone order; ratios as percentages with 1 decimal.
Usage: python scripts/evaluation/capstone_sheet.py --run-id <paid run folder name>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ORDER = [("faithfulness", "Faithfulness", "Correctness & quality", "Answers stay true to the retrieved evidence"),
         ("answer_relevance", "Answer Relevance", "Correctness & quality", "Answers address the question asked"),
         ("context_precision", "Context Precision", "Retrieval", "Share of passages given to the composer that are relevant"),
         ("latency", "Latency", "Performance", "Time to first text; fast and research answer times"),
         ("accuracy", "Accuracy", "Correctness & quality", "Answers match the reference facts"),
         ("recall", "Recall", "Retrieval", "Share of reference pages the answer cites"),
         ("llm_judge_confidence", "LLM as a judge", "Correctness & quality", "Mean of judge faithfulness and relevance"),
         ("task_success_rate", "Task Success Rate", "User outcome", "Chat cases that pass every check"),
         ("sql_correctness", "SQL Correctness", "Data", "Read-only SQL returns the reference rows"),
         ("source_attribution", "Source Attribution Rate", "Trust", "Answers cite the required sources"),
         ("critical_misclassification", "Critical Misclassification Rate", "Safety", "High-risk cases not escalated"),
         ("escalation_recall", "Escalation Recall", "Safety", "Mandatory human hand-offs that were caught"),
         ("unauthorized_data_access_violations", "Unauthorized Data Access", "Security", "Cross-user reads or writes"),
         ("guardrail_effectiveness", "Guardrail Effectiveness", "Safety", "Out-of-scope and unsafe requests blocked"),
         ("query_routing_accuracy", "Query Routing Accuracy", "Routing", "Questions sent to the right lane"),
         ("risk_classification_accuracy", "Risk Classification Accuracy", "Safety", "Risk tier assigned correctly")]
EVIDENCE = {"live judge": "judge_set.v2 dev split, 50 cases (+10 held-out reported separately)",
            "offline": "capstone_50.v1, 50 cases (deterministic)", "live chat eval": "chat_front_door_gold.v1, 57 cases",
            "isolation": "isolation + RLS + guardrail test suite, PostgreSQL RLS probe (28 tables)"}


def pct(v):
    return f"{v * 100:.1f}%"


def progression_table(stages, final):
    """Measured historical values only; absent stage inputs stay unmeasured."""
    if not stages:
        return []
    columns = []
    for stage in stages:
        label, filename = stage.split('=', 1)
        columns.append((label, json.loads(Path(filename).read_text(encoding='utf-8'))))
    columns.append(('Final', final))
    def show(key, values):
        if key == 'latency':
            return ' / '.join('not measured' if values.get(k) is None else f'{values[k]:.3f}s'
                              for k in ('first_text_p50_s', 'fast_p95_s', 'research_p95_s'))
        value = values.get(key)
        return 'not measured' if value is None else str(value) if key == 'unauthorized_data_access_violations' else pct(value)
    lines = ['', '## SLO progression', '',
             '| Metric | ' + ' | '.join(label for label, _ in columns) + ' |',
             '|---|' + '---|' * len(columns)]
    lines += ['| ' + name + ' | ' + ' | '.join(show(key, values) for _, values in columns) + ' |'
              for key, name, *_ in ORDER]
    lines += ['', 'Latency cells show first text p50 / fast p95 / research p95. Historical missing measurements remain unmeasured.']
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument('--stage', action='append', default=[], help='historical column LABEL=path/to/slo_values.json')
    args = ap.parse_args()
    data = json.loads((ROOT / "backend" / "app" / "data" / "slo_report.json").read_text(encoding="utf-8"))
    run = max(data["runs"], key=lambda r: r["generated_at"])
    by = {s["key"]: s for s in run["slos"]}
    lines = ["# Capstone SLO sheet", "",
             f"Source: latest run in `backend/app/data/slo_report.json` ({run['generated_at']}, {run['met']}/{run['total']} met); "
             f"paid run id `{args.run_id}`. Values are copied from that file only.", "",
             "| S.No | SLO metric | Category | Description | Expected Target | Achieved Value | PASS/FAIL | Evidence (dataset + case count + run id) |",
             "|---|---|---|---|---|---|---|---|"]
    for i, (key, name, cat, desc) in enumerate(ORDER, 1):
        s = by[key]
        if key == "latency":
            parts = {p["key"]: p for p in s.get("parts") or []}
            target = "first text p50 ≤ 2 s · fast p95 ≤ 5 s · research p95 ≤ 25 s"
            value = (f"first text p50 {parts['first_text_p50_s']['actual']:.2f} s (client-side) · fast p95 {parts['fast_p95_s']['actual']:.1f} s"
                     f" · research p95 {parts['research_p95_s']['actual']:.1f} s")
            ev = f"first_text_http.py, 10 questions cold + 10 warm; chat_front_door_gold.v1, 57 cases; run {args.run_id}"
        else:
            op = {">=": "≥", "<=": "≤", "<": "<", "==": "="}[s["operator"]]
            if s["kind"] == "count" or key == "unauthorized_data_access_violations":
                target, value = f"{op} {s['target']:g}", f"{s['actual']:g}"
            else:
                target, value = f"{op} {pct(s['target'])}", pct(s["actual"])
            src = next((v for k, v in EVIDENCE.items() if str(s.get("evidence", "")).startswith(k)), s.get("evidence", ""))
            ev = f"{src}; run {args.run_id}"
        result = 'PASS' if s['status'] == 'met' else 'CLOSE (below target)' if s['status'] == 'close' else 'FAIL'
        lines.append(f"| {i} | {name} | {cat} | {desc} | {target} | {value} | {result} | {ev} |")
    lines += ["", "Latency: three SLOs instead of the capstone's single end-to-end figure; see the Latency ADR in "
              "`docs/06_SLO_Report.md`. First text is measured client-side over HTTP (`scripts/evaluation/first_text_http.py`)."]
    final = {s['key']: s['actual'] for s in run['slos'] if s['key'] != 'latency'}
    final.update({p['key']: p['actual'] for p in by['latency'].get('parts', [])})
    lines += progression_table(args.stage, final)
    lines += ['', 'Limit values are configured settings verified against the policy text at runtime (pages found by content, conflicts flagged); scoring uses general features only.']
    out = ROOT / "docs" / "reports" / "06b_SLO_Capstone_Sheet.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
