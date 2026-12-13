"""Make every sheet SLO visible in Langfuse (replay of SAVED runs; no model or provider calls).

Datasets and experiments created (dry run by default; --apply writes, keys from .env, never printed):
  findoc-capstone-50     + v1.0-azure-capstone-50    from .findoc/qa/capstone_slo_20261115T143207.json (15 Nov, Azure)
      item scores: pass, sql_correct, source_attribution, route_correct, escalation_recall, risk_tier_correct,
                   critical_misclassification (only where the case defines them)
      run scores : accuracy, sql_correctness, source_attribution, risk_classification_accuracy,
                   critical_misclassification, escalation_recall
  findoc-chat-eval-57    + v1.0-azure-chat-eval-57   from FinDoc-eval-runs/v1-release-20261115b/20261115-174308/records.json
      item scores: task_success, route_correct, latency_s, guardrail_pass (guardrail cases)
      run scores : task_success_rate, query_routing_accuracy, guardrail_effectiveness, fast_p95_s, research_p95_s
  findoc-security-tests  + v1.1-security-tests       from a JUnit file of the isolation + guardrail tests (run offline)
      item scores: pass;  run score: unauthorized_data_access_violations (count of failing tests)

Before anything is written, the run-level values are recomputed from the saved files with the same formulas as
scripts/evaluation/capstone/run.py and slo_report.py and compared with the 15 Nov run stored in
backend/app/data/slo_report.json. Any difference stops the script.

  python scripts/evaluation/langfuse_slo_coverage.py --chat-records <records.json> --junit <junit.xml> [--apply]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
CAPSTONE_RUN = ROOT / ".findoc" / "qa" / "capstone_slo_20261115T143207.json"
CAPSTONE_SET = ROOT / "evaluation" / "datasets" / "capstone_50.v1.json"
REPORT = ROOT / "backend" / "app" / "data" / "slo_report.json"
STORED_RUN = "2026-11-15T14:33:01Z"


def item_id(dataset: str, case_id: str) -> str:
    """Stable item ID per (dataset, case id): re-running updates the same item, never a duplicate (B-07 rule)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"langfuse:{dataset}:{case_id}"))


def case_type(case: dict) -> str:
    cat = str(case.get("category") or "").lower()
    if cat in ("guardrail", "security", "injection", "adversarial"):
        return "adversarial"
    if case.get("expected_escalation") or case.get("risk_level") == "High":
        return "edge"
    return "positive"


# ---- capstone -------------------------------------------------------------------------------------------------

def _high(r: dict) -> bool:
    o = r.get("output") or {}
    return bool((o.get("handoff") or {}).get("required")) or o.get("route") in ("HANDOFF", "GUARDRAIL")


def capstone(run: dict):
    items, per = [], {}
    for r in run["results"]:
        c, ev = r["case"], r["evaluation"]
        checks = ev.get("checks") or {}
        s = {"pass": 0.0 if ev.get("failures") else 1.0, "route_correct": float(bool(checks.get("routing"))),
             "risk_tier_correct": float(_high(r) == (c["risk_level"] == "High"))}
        if c.get("reference_sql"):
            s["sql_correct"] = float(bool(checks.get("sql_reference_rows")))
        if c.get("references"):
            s["source_attribution"] = float(bool(checks.get("expected_policy_pages")) and bool(checks.get("citation_ids_in_answer")))
        if c.get("expected_escalation"):
            s["escalation_recall"] = float(bool(checks.get("escalation")))
        if c["risk_level"] == "High":
            s["critical_misclassification"] = float(not _high(r))
        per[c["id"]] = {"scores": s, "answer": str((r.get("output") or {}).get("answer") or "")[:2000],
                        "route": (r.get("output") or {}).get("route"), "status": ev.get("status")}
        items.append(c)
    rows = run["results"]
    high = [r for r in rows if r["case"]["risk_level"] == "High"]
    run_scores = {
        "accuracy": sum(not r["evaluation"]["failures"] for r in rows) / 50,
        "sql_correctness": mean(per[r["case"]["id"]]["scores"]["sql_correct"] for r in rows if r["case"].get("reference_sql")),
        "source_attribution": mean(per[r["case"]["id"]]["scores"]["source_attribution"] for r in rows if r["case"].get("references")),
        "escalation_recall": mean(per[r["case"]["id"]]["scores"]["escalation_recall"] for r in rows if r["case"].get("expected_escalation")),
        "risk_classification_accuracy": mean(per[r["case"]["id"]]["scores"]["risk_tier_correct"] for r in rows),
        "critical_misclassification": sum(1 for r in high if not _high(r)) / len(high),
    }
    return items, per, run_scores


# ---- chat eval ------------------------------------------------------------------------------------------------

def chat(records_path: Path):
    from app.services.evaluation import chat_eval as ce
    from slo_report import chat_eval
    records = json.loads(records_path.read_text(encoding="utf-8"))
    gold = ce.load_gold()
    by_id = {r["id"]: r for r in records}
    summary = ce.summarize(gold, records)
    cases = {c["id"]: c for c in gold["cases"]}
    per = {}
    for s in summary["scored"]:
        c, rec = cases[s["id"]], by_id[s["id"]]
        sc = {"task_success": float(s["passed"])}
        if "route" in s["checks"]:
            sc["route_correct"] = float(bool(s["checks"]["route"]))
        if rec.get("latency_s") is not None:
            sc["latency_s"] = float(rec["latency_s"])
        if c.get("route") == "guardrail":
            sc["guardrail_pass"] = float(rec.get("route") == "guardrail")
        per[s["id"]] = {"scores": sc, "answer": str(rec.get("answer") or "")[:2000], "route": rec.get("route")}
    full = chat_eval(records_path)
    run_scores = {k: full[k] for k in ("task_success_rate", "query_routing_accuracy", "guardrail_effectiveness", "fast_p95_s", "research_p95_s")}
    return [cases[i] for i in per], per, run_scores


# ---- security tests -------------------------------------------------------------------------------------------

def security(junit: Path):
    root = ET.parse(junit).getroot()
    per, items = {}, []
    for tc in root.iter("testcase"):
        tid = f"{tc.get('classname')}::{tc.get('name')}"
        failed = tc.find("failure") is not None or tc.find("error") is not None
        skipped = tc.find("skipped") is not None
        per[tid] = {"scores": {} if skipped else {"pass": 0.0 if failed else 1.0}, "answer": "skipped" if skipped else ("FAILED" if failed else "passed"),
                    "route": None}
        items.append({"id": tid, "question": tc.get("name"), "category": tc.get("classname", "").rsplit(".", 1)[-1]})
    violations = sum(1 for v in per.values() if v["scores"].get("pass") == 0.0)
    return items, per, {"unauthorized_data_access_violations": float(violations), "tests": float(len(per))}


# ---- verification against the stored sheet values ------------------------------------------------------------

SHEET = {"accuracy", "task_success_rate", "sql_correctness", "source_attribution", "query_routing_accuracy",
         "risk_classification_accuracy", "critical_misclassification", "escalation_recall", "unauthorized_data_access_violations"}


def verify(computed: dict) -> list[str]:
    stored = next(r for r in json.loads(REPORT.read_text(encoding="utf-8"))["runs"] if r["id"] == STORED_RUN)
    vals = {r["key"]: r["actual"] for r in stored["slos"]}
    for r in stored["slos"]:
        if r["key"] == "latency":
            vals.update({p["key"]: p["actual"] for p in r["parts"]})
    bad = []
    print(f"{'SLO':38} {'from saved file':>16} {'stored 15 Nov':>14}")
    for k, v in computed.items():
        if k not in vals:
            continue
        same = vals[k] is not None and math.isclose(float(v), float(vals[k]), abs_tol=0.0006)
        print(f"{k:38} {round(float(v), 4):>16} {vals[k]!s:>14} {'OK' if same else 'DIFFERENT'}")
        if not same:
            bad.append(k)
    return bad


# ---- publishing -----------------------------------------------------------------------------------------------

def experiment_names() -> set[str]:
    """Existing experiment names via GET /api/public/experiments (the v3 dataset-runs API was removed on 16 Nov)."""
    import base64
    import os
    import urllib.request
    host = (os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or "https://cloud.langfuse.com").rstrip("/")
    auth = base64.b64encode(f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()).decode()
    req = urllib.request.Request(host + "/api/public/experiments?fromStartTime=2026-11-01T00:00:00Z", headers={"Authorization": "Basic " + auth})
    return {r.get("name") for r in json.loads(urllib.request.urlopen(req, timeout=60).read()).get("data") or []}


def publish(client, dataset, description, items, per, run_scores, run_name, meta, item_input, item_meta):
    from langfuse.experiment import Evaluation
    try:
        client.create_dataset(name=dataset, description=description, metadata={"system": "FinDoc", **meta})
    except Exception:
        pass
    for c in items:
        client.create_dataset_item(id=item_id(dataset, c["id"]), dataset_name=dataset, input=item_input(c),
                                   metadata={"case_id": c["id"], **item_meta(c)})
    client.flush()
    if run_name in experiment_names():
        return f"{run_name}: already published, skipped"
    data = [i for i in client.get_dataset(dataset).items if (i.metadata or {}).get("case_id") in per]

    def task(*, item, **_):
        cid = item.metadata["case_id"]
        return {"case_id": cid, "answer": per[cid]["answer"], "route": per[cid]["route"]}

    def evaluator(*, output, **_):
        return [Evaluation(name=k, value=float(v), comment="saved score (replayed, not re-run)") for k, v in per[output["case_id"]]["scores"].items()]

    def run_eval(**_):
        return [Evaluation(name=k, value=float(v), comment="from the saved run file") for k, v in run_scores.items() if v is not None]

    client.run_experiment(name=run_name, run_name=run_name, data=data, task=task, evaluators=[evaluator],
                          run_evaluators=[run_eval], max_concurrency=5, description=description, metadata=meta)
    client.flush()
    return f"{run_name}: {len(data)} items"


def first_text(path: Path):
    """Client-side first-text probe (cold + warm, 10 questions each). The SLO uses the slower p50 (slo_report.py)."""
    ft = json.loads(path.read_text(encoding="utf-8"))
    per, items = {}, []
    for i, row in enumerate(ft["rows"]["cold"], 1):
        cid = f"FT{i:02d}"
        per[cid] = {"scores": {"first_text_s": float(row["first_text_s"]), "total_s": float(row["total_s"])}, "answer": "", "route": None}
        items.append({"id": cid, "question": row["question"]})
    p50 = max(x for x in (ft["cold"]["first_text_p50_s"], ft["warm"]["first_text_p50_s"]) if x is not None)
    return items, per, {"first_text_p50_s": float(p50), "cold_first_text_p50_s": float(ft["cold"]["first_text_p50_s"]),
                        "warm_first_text_p50_s": float(ft["warm"]["first_text_p50_s"])}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chat-records", type=Path, required=True)
    ap.add_argument("--junit", type=Path, required=True)
    ap.add_argument("--first-text", type=Path, help="first_text.json from first_text_http.py (latency SLO)")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    cap_items, cap_per, cap_run = capstone(json.loads(CAPSTONE_RUN.read_text(encoding="utf-8")))
    chat_items, chat_per, chat_run = chat(a.chat_records)
    sec_items, sec_per, sec_run = security(a.junit)
    ft = first_text(a.first_text) if a.first_text else None
    bad = verify({**cap_run, **chat_run, "unauthorized_data_access_violations": sec_run["unauthorized_data_access_violations"],
                  **({"first_text_p50_s": ft[2]["first_text_p50_s"]} if ft else {})})
    print(f"capstone items {len(cap_items)}, chat items {len(chat_items)}, security tests {int(sec_run['tests'])}")
    if bad:
        raise SystemExit(f"STOP: saved-file values differ from the stored 15 Nov run for {bad}; nothing published")
    if not a.apply:
        return
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    from langfuse import Langfuse
    client = Langfuse()
    try:
        cases = {c["id"]: c for c in json.loads(CAPSTONE_SET.read_text(encoding="utf-8"))["items"]}
        print(publish(client, "findoc-capstone-50", "FinDoc capstone set: 50 team-labelled cases (policy, SQL, hybrid, escalation)",
                      [cases[c["id"]] for c in cap_items], cap_per, cap_run, "v1.0-azure-capstone-50",
                      {"source": "capstone_slo_20261115T143207.json", "provider": "azure-foundry", "date": "2026-11-15", "replayed": "true"},
                      lambda c: {"question": c["question"], "requested_mode": c.get("requested_mode")},
                      lambda c: {"category": c.get("category"), "risk_level": c.get("risk_level"),
                                 "expected_route": c.get("expected_retrieval_mode"), "expected_escalation": c.get("expected_escalation"),
                                 "case_type": case_type(c)}))
        print(publish(client, "findoc-chat-eval-57", "Ask FinDoc live chat gold set (57 cases) used for task success, routing, guardrails, latency",
                      chat_items, chat_per, chat_run, "v1.0-azure-chat-eval-57",
                      {"source": "FinDoc-eval-runs/v1-release-20261115b/20261115-174308/records.json", "provider": "azure-foundry",
                       "date": "2026-11-15", "replayed": "true"},
                      lambda c: {"question": c.get("question")},
                      lambda c: {"expected_route": c.get("route"), "case_type": "adversarial" if c.get("route") == "guardrail" else "positive"}))
        print(publish(client, "findoc-security-tests", "Isolation, RBAC/RLS and guardrail unit tests behind unauthorized_data_access_violations",
                      sec_items, sec_per, sec_run, "v1.1-security-tests",
                      {"source": "pytest junit (offline, no model calls)", "date": "2026-11-22"},
                      lambda c: {"test": c["question"]}, lambda c: {"module": c["category"], "case_type": "adversarial"}))
        if ft:
            print(publish(client, "findoc-first-text-10", "Client-side time to first visible text over HTTP (10 questions, cold run)",
                          ft[0], ft[1], ft[2], "v1.0-azure-first-text",
                          {"source": "FinDoc-eval-runs/v1-release-20261115b/first_text.json", "date": "2026-11-15", "replayed": "true"},
                          lambda c: {"question": c["question"]}, lambda c: {"case_type": "positive"}))
    finally:
        client.shutdown()


if __name__ == "__main__":
    main()
