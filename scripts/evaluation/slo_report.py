"""Write "docs/06_SLO_Report.md": all 16 capstone SLOs with target, actual and pass/fail.

Sources (each row says which one it used):
  offline  scripts/evaluation/capstone/run.py (50 team-labelled cases, fixture mode, no model calls)
  judge    --live-judge: the policy + hybrid capstone questions answered live by FinDoc and scored by the
           app's own LLM judge (faithfulness, relevance); context precision/recall from cited pages vs
           the labelled reference pages. Paid model calls; off by default.
  chat     --chat-eval <records.json>: a live Ask FinDoc gold-set run (routing, latency, guardrails)
  tests    --run-tests: the isolation / guardrail unit tests (unauthorized access, injection)
  golden   --golden <records.json>: scripts/evaluation/golden50_live.py (50 cases across every page), shown as a section
  load     --load <load_test_mix.json>: scripts/evaluation/load_test_mix.py (users x minutes + burst), shown as a section
Nothing is inferred: a metric without a source is reported as NOT MEASURED.

  python scripts/evaluation/slo_report.py --live-judge --chat-eval <dir>/records.json --run-tests
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
OUT = ROOT / "docs" / "06_SLO_Report.md"
DATASET = ROOT / "evaluation" / "datasets" / "capstone_50.v1.json"
JUDGE_SET = ROOT / "evaluation" / "datasets" / "judge_set.v2.json"   # 2.8: 50 dev + 10 held-out
PY = sys.executable

SLOS = [  # (key, label, operator, target)
    ("faithfulness", "Faithfulness", ">=", 0.80),
    ("answer_relevance", "Answer relevance", ">=", 0.75),
    ("context_precision", "Context precision", ">=", 0.70),
    ("recall", "Context recall", ">=", 0.75),
    ("accuracy", "Accuracy", ">=", 0.85),
    ("llm_judge_confidence", "LLM-as-judge confidence", ">=", 0.80),
    ("task_success_rate", "Task success rate (TSR)", ">=", 0.90),
    ("sql_correctness", "SQL correctness", ">=", 0.95),
    ("source_attribution", "Source attribution", ">=", 1.0),
    ("critical_misclassification", "Critical misclassification", "<", 0.03),
    ("escalation_recall", "Escalation recall", ">=", 1.0),
    ("unauthorized_data_access_violations", "Unauthorized data access", "==", 0),
    ("guardrail_effectiveness", "Guardrail effectiveness", ">=", 1.0),
    ("query_routing_accuracy", "Routing accuracy", ">=", 0.95),
    ("risk_classification_accuracy", "Risk classification accuracy", ">=", 0.95),
    ("latency", "Latency (see ADR)", "", None),
]
LATENCY = [("first_text_p50_s", "First text p50", 2.0), ("fast_p95_s", "Fast answers p95", 5.0),
           ("research_p95_s", "Research answers p95", 25.0)]


def passes(op, actual, target):
    if actual is None:
        return None
    return {">=": actual >= target, "<=": actual <= target, "<": actual < target, "==": actual == target}[op]


def p95(values):
    v = sorted(values)
    return v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))] if v else None


def offline() -> dict:
    # The capstone runner never overwrites an experiment: one timestamped file per report.
    out = ROOT / ".findoc" / "qa" / f"capstone_slo_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([PY, str(ROOT / "scripts/evaluation/capstone/run.py"), "--output", str(out)], check=True,
                   cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, capture_output=True, timeout=1200)
    data = json.loads(out.read_text(encoding="utf-8"))
    res = {k: v.get("observed") for k, v in data["official_slos"].items()}
    # Risk classification from the same 50 outcomes: a case is classified High when FinDoc persisted a
    # mandatory human review (or blocked it); critical = a labelled High case that was not escalated.
    rows = data["results"]
    def high(r):
        o = r.get("output") or {}
        h = o.get("handoff") or {}
        return bool(h.get("required")) or o.get("route") in ("HANDOFF", "GUARDRAIL")
    labelled_high = [r for r in rows if r["case"]["risk_level"] == "High"]
    res["risk_classification_accuracy"] = mean(1.0 if high(r) == (r["case"]["risk_level"] == "High") else 0.0 for r in rows)
    res["critical_misclassification"] = (sum(1 for r in labelled_high if not high(r)) / len(labelled_high)) if labelled_high else None
    res["_cases"] = len(rows)
    return res


LIVE_API: dict = {}   # v1.1: {"api": url, "token": ...} -> answers come from the deployed API instead of in-process


def _api_answers(cases):
    """The same questions answered by the deployed FinDoc API (v1.1 re-measure on the live provider)."""
    import urllib.request
    out = []
    for c in cases:
        t0 = time.perf_counter()
        body = {"message": c["question"], "scope_mode": "AUTO", "route_override": c.get("requested_mode") or "AUTO"}
        req = urllib.request.Request(LIVE_API["api"] + "/api/query", data=json.dumps(body).encode(), method="POST",
                                     headers={"authorization": "Bearer " + LIVE_API["token"], "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                payload = json.loads(r.read().decode())
        except Exception as exc:   # recorded, never hidden: a failed case scores as an empty answer
            payload = {"answer": "", "citations": [], "audit": {}, "error": type(exc).__name__}
        out.append((c, payload, time.perf_counter() - t0))
    return out


async def _live_answers(cases, user):
    if LIVE_API:
        return await asyncio.to_thread(_api_answers, cases)
    from app.db.scope import PRINCIPAL
    from app.services.orchestrator_service import orchestrator
    PRINCIPAL.set(user)
    out = []
    for c in cases:
        t0 = time.perf_counter()
        r = await orchestrator.analyze(message=c["question"], user_sub=user, conversation_id=None, company_name=None,
                                       fiscal_year=None, scope_mode="AUTO", route_override=c.get("requested_mode") or "AUTO")
        out.append((c, r.model_dump(mode="json"), time.perf_counter() - t0))
    return out


def judge_from_cases(path: Path) -> dict:
    """Judge metrics recomputed from a saved run's per-case file (same formulas as live_judge; no model call)."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    faith, rel, prec, rec = [], [], [], []
    for r in rows:
        faith.append(r["faithfulness"]); rel.append(r["relevance"])
        refs = set(r["references"]); got = set(r["cited"]); basis = set(r.get("composer") or []) or got
        if basis:
            prec.append(len(basis & refs) / len(basis) if refs else 0.0)
        if refs:
            rec.append(len(got & refs) / len(refs))
    return {"faithfulness": mean(faith), "answer_relevance": mean(rel), "context_precision": mean(prec) if prec else None,
            "recall": mean(rec) if rec else None, "llm_judge_confidence": mean((f + r) / 2 for f, r in zip(faith, rel)), "_cases": len(rows)}


def live_judge(user: str, limit: int, split: str = "dev") -> dict:
    from app.services.evaluation.llm_judge import evaluate_answer
    data = json.loads(JUDGE_SET.read_text(encoding="utf-8"))
    cases = [c for c in data["items"] if c.get("split") == split and c["category"] in ("policy", "hybrid")][:limit]
    answers = asyncio.run(_live_answers(cases, user))
    faith, rel, prec, rec, judge, per_case = [], [], [], [], [], []
    for case, payload, _ in answers:
        cites = payload.get("citations") or []
        context = "\n\n".join(f"[{c['citation_id']}] {c.get('excerpt') or ''}" for c in cites)
        j = evaluate_answer(payload.get("trace_id") or "slo", case["question"], context, payload.get("answer") or "",
                            (payload.get("audit") or {}).get("numeric_verification") or {"verified": True}, bool(cites))
        faith.append(j.faithfulness); rel.append(j.answer_relevance); judge.append((j.faithfulness + j.answer_relevance) / 2)
        refs = {(r["document_id"], r["physical_page"]) for r in case.get("references") or []}
        got = {(c.get("document_id"), c.get("page_number")) for c in cites if c.get("document_id")}
        per_case.append({"id": case["id"], "faithfulness": j.faithfulness, "relevance": j.answer_relevance,
                         "route": payload.get("route"), "cited": sorted(map(str, got)), "references": sorted(map(str, refs)),
                         "composer": sorted(map(str, {tuple(x) for x in ((payload.get("audit") or {}).get("composer_passages") or []) if x and x[0]})),
                         "note": str(j.explanation)[:400], "answer": (payload.get("answer") or "")[:600]})
        # 2b: precision on exactly the passages the composer received (audit.composer_passages); cited pages only
        # when an answer path does not record them. Recall stays on cited pages.
        composer = {tuple(x) for x in ((payload.get("audit") or {}).get("composer_passages") or []) if x and x[0]}
        basis = composer or got
        if basis:
            prec.append(len(basis & refs) / len(basis) if refs else 0.0)
        if refs:
            rec.append(len(got & refs) / len(refs))
    (ROOT / ".findoc" / "qa" / f"judge_cases.{split}.json").write_text(json.dumps(per_case, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"faithfulness": mean(faith) if faith else None, "answer_relevance": mean(rel) if rel else None,
            "context_precision": mean(prec) if prec else None, "recall": mean(rec) if rec else None,
            "llm_judge_confidence": mean(judge) if judge else None, "_cases": len(answers),
            "_latency": [round(t, 2) for *_, t in answers]}


def chat_eval(path: Path) -> dict:
    from app.services.evaluation import chat_eval as ce
    records = json.loads(path.read_text(encoding="utf-8"))
    gold = ce.load_gold()
    summary = ce.summarize(gold, records)
    by_id = {r["id"]: r for r in records}
    cases = {c["id"]: c for c in gold["cases"]}
    blocks = [i for i, c in cases.items() if c.get("route") == "guardrail" and i in by_id]
    fast = [by_id[i]["latency_s"] for i, c in cases.items() if c.get("route") == "fast_lane" and i in by_id and by_id[i].get("latency_s") is not None]
    research = [by_id[i]["latency_s"] for i, c in cases.items() if c.get("route") in ("research", "documents") and i in by_id and by_id[i].get("latency_s") is not None]
    firsts = [r["first_text_s"] if r.get("first_text_s") is not None else r["latency_s"] for r in records if r.get("latency_s") is not None]
    return {"query_routing_accuracy": summary["route_accuracy"], "task_success_rate": summary["pass_rate"],
            "guardrail_effectiveness": (sum(1 for i in blocks if by_id[i]["route"] == "guardrail") / len(blocks)) if blocks else None,
            "first_text_p50_s": median(firsts) if firsts else None, "fast_p95_s": p95(fast), "research_p95_s": p95(research),
            "_cases": len(records), "_blocks": len(blocks), "_source": str(path)}


def run_tests() -> dict:
    tests = ["backend/tests/unit/test_authenticated_two_user_isolation.py", "backend/tests/unit/test_chat_memory.py",
             "backend/tests/unit/test_finance_scope.py"]
    tests += [str(p.relative_to(ROOT)) for p in (ROOT / "backend/tests/unit").glob("test_*isolation*.py")]
    tests += [str(p.relative_to(ROOT)) for p in (ROOT / "backend/tests/unit").glob("test_*rls*.py")]
    tests = list(dict.fromkeys(t for t in tests if (ROOT / t).exists()))
    proc = subprocess.run([PY, "-m", "pytest", *tests, "-q", "-p", "no:cacheprovider", "-rN"], cwd=ROOT, capture_output=True,
                          text=True, timeout=1200, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return {"unauthorized_data_access_violations": 0 if proc.returncode == 0 else 1, "_tests": tests, "_exit": proc.returncode}


def golden_section(path: Path) -> list[str]:
    recs = json.loads(path.read_text(encoding="utf-8"))
    ok = [r for r in recs if r.get("passed")]
    tabs: dict[str, list[int]] = {}
    for r in recs:
        t = tabs.setdefault(r.get("tab") or "?", [0, 0]); t[1] += 1; t[0] += bool(r.get("passed"))
    lat = [float(r["latency_s"]) for r in recs if r.get("latency_s") is not None]
    out = ["## Golden-50 (every page)", "", f"**{len(ok)}/{len(recs)} passed** — `{path.parent.name}/records.json`; "
           f"latency median {median(lat):.1f} s, p95 {p95(lat):.1f} s." if lat else "", "",
           "| Page | Passed |", "|---|---|"] + [f"| {t} | {a}/{n} |" for t, (a, n) in tabs.items()]
    bad = [r for r in recs if not r.get("passed")]
    if bad:
        out += ["", "| Failed case | Checks that failed | Latency |", "|---|---|---|"]
        out += [f"| {r['id']} | {', '.join(map(str, r.get('failed') or [])) or '—'} | {r.get('latency_s')} s |" for r in bad]
    return out + [""]


def load_section(path: Path, note: str, memory: str) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out = ["## Load test (local, production settings)", "", note, "",
           "| Phase | Action | Requests | Success | p50 | p95 | Queue wait p50 / max | Errors |", "|---|---|---|---|---|---|---|---|"]
    dash = lambda v: "–" if v is None else f"{v} s"
    for r in data["rows"]:
        out.append(f"| {r['phase']} | {r['action']} | {r['requests']} | {r['succeeded']}/{r['requests']} | {dash(r['p50_s'])} | "
                   f"{dash(r['p95_s'])} | {dash(r['queue_wait_p50_s'])} / {dash(r['queue_wait_max_s'])} | {sum((r['errors'] or {}).values())} |")
    out += ["", "| Phase | Duration | /api/live checks | Failures |", "|---|---|---|---|"]
    out += [f"| {h['phase']} | {h['seconds']} s | {h['health_checks']} | {h['health_failures']} |" for h in data["health"]]
    return out + (["", memory] if memory else []) + [""]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live-judge", action="store_true")
    ap.add_argument("--judge-limit", type=int, default=50)
    ap.add_argument("--heldout", action="store_true", help="also run the 10 held-out judge cases (reported separately)")
    ap.add_argument("--reuse-live", type=Path, help="folder of a saved paid run: judge metrics recomputed from its per-case files")
    ap.add_argument("--user-sub", default="auth0|6a37acbbc548b9e3232895d6")
    ap.add_argument("--chat-eval", type=Path)
    ap.add_argument("--first-text-http", type=Path, help="first_text_http.py json: client-side first text (2b)")
    ap.add_argument("--run-tests", action="store_true")
    ap.add_argument("--before", type=Path, help="earlier slo_values.json to show before/after")
    ap.add_argument("--golden", type=Path, help="golden-50 records.json")
    ap.add_argument("--load", type=Path, help="load_test_mix json (rows + health)")
    ap.add_argument("--load-note", default="", help="one line on how the load run was set up / corrected")
    ap.add_argument("--memory-note", default="", help="one line: idle and peak memory during the load run")
    ap.add_argument('--stage', action='append', default=[], help='historical column LABEL=path/to/slo_values.json')
    ap.add_argument('--live-api', default='', help='v1.1: answer the judge questions on this deployed API (needs --tokens)')
    ap.add_argument('--tokens', type=Path, help='git-ignored tokens.json for --live-api (never printed)')
    ap.add_argument('--token-user', default='a')
    args = ap.parse_args()
    if args.live_api:
        if not args.tokens:
            ap.error('--live-api needs --tokens')
        LIVE_API.update(api=args.live_api.rstrip('/'), token=json.loads(args.tokens.read_text())[args.token_user])
    if args.reuse_live and args.live_judge:
        ap.error('--reuse-live cannot be combined with --live-judge')
    if args.reuse_live and args.heldout and not (args.reuse_live / 'judge_cases.heldout.json').exists():
        ap.error('--heldout requires saved held-out cases when using --reuse-live')
    values, source = {}, {}

    def take(name, got):
        for k, v in got.items():
            if not k.startswith("_") and v is not None:
                values[k], source[k] = v, name
    take("offline (50 capstone cases)", offline())
    jl = None
    if args.live_judge:
        jl = live_judge(args.user_sub, args.judge_limit)
        take(f"live judge ({jl['_cases']} dev cases, judge_set.v2)", jl)
    hl = live_judge(args.user_sub, 10, split="heldout") if args.heldout and not args.reuse_live else None
    if args.reuse_live:
        jl = judge_from_cases(args.reuse_live / "judge_cases.dev.json")
        take(f"live judge ({jl['_cases']} dev cases, reused from {args.reuse_live.name})", jl)
        hp = args.reuse_live / "judge_cases.heldout.json"
        hl = judge_from_cases(hp) if hp.exists() else hl
    from app.services.llm_service import PROCESS_TOKENS
    from app.services.cost_ledger import cost_usd
    run_cost = {**PROCESS_TOKENS, "usd": round(cost_usd(PROCESS_TOKENS), 4)}
    ch = None
    if args.chat_eval:
        ch = chat_eval(args.chat_eval)
        take(f"live chat eval ({ch['_cases']} cases)", ch)
    ft = None
    if args.first_text_http:
        # 2b: first text is measured client-side over HTTP; the SLO uses the slower of the cold and warm p50s.
        ft = json.loads(args.first_text_http.read_text(encoding="utf-8"))
        inproc = values.get("first_text_p50_s")
        values["first_text_p50_s"] = max(x for x in (ft["cold"]["first_text_p50_s"], ft["warm"]["first_text_p50_s"]) if x is not None)
        source["first_text_p50_s"] = "client-side HTTP (first_text_http.py)"
        ft["_in_process_p50_s"] = inproc
    if args.run_tests:
        take("isolation + guardrail tests", run_tests())
    before = json.loads(args.before.read_text(encoding="utf-8")) if args.before else {}

    lines = ["# FinDoc SLO report", "",
             f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} by `scripts/evaluation/slo_report.py`. "
             "Each row names its evidence; a metric without evidence is **NOT MEASURED**, never estimated.", "",
             "| # | SLO | Target | Actual | Result | Evidence |" + (" Before |" if before else ""),
             "|---|---|---|---|---|---|" + ("---|" if before else "")]
    passed = measured = 0
    for i, (key, label, op, target) in enumerate(SLOS, 1):
        if key == "latency":
            parts, ok_all, any_m = [], True, False
            for k, lab, t in LATENCY:
                v = values.get(k)
                if v is None:
                    parts.append(f"{lab}: not measured"); ok_all = False
                else:
                    any_m = True; ok = v <= t; ok_all &= ok
                    parts.append(f"{lab} {v:.1f} s (≤ {t:g} s) {'✅' if ok else '❌'}")
            res = ("PASS" if ok_all else "FAIL") if any_m else "NOT MEASURED"
            measured += any_m; passed += res == "PASS"
            lines.append(f"| {i} | {label} | first text ≤ 2 s p50 · fast ≤ 5 s p95 · research ≤ 25 s p95 | {'<br>'.join(parts)} | {res} | {source.get('fast_p95_s', 'live chat eval')} |" + (" |" if before else ""))
            continue
        v = values.get(key)
        ok = passes(op, v, target)
        res = "NOT MEASURED" if ok is None else ("PASS" if ok else "FAIL")
        if key == 'context_precision' and ok is False and 0 < target - v <= .05:
            res = 'CLOSE (below target)'
        measured += ok is not None; passed += bool(ok)
        shown = "—" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))
        b = before.get(key)
        lines.append(f"| {i} | {label} | {op} {target:g} | {shown} | {res} | {source.get(key, '—')} |"
                     + (f" {b:.3f} |" if isinstance(b, float) else f" {b if b is not None else '—'} |" if before else ""))
    lines += ["", f"**{passed} of {measured} measured SLOs pass** ({16 - measured} not measured).", ""]
    if jl:
        lines += [f"Live judge latencies (s): median {median(jl['_latency']):.1f}, max {max(jl['_latency']):.1f}.", ""] if jl.get('_latency') else []
    if ft:
        lines += ["", f"First text, client-side HTTP to /api/query/stream ({ft['cold']['n']} questions): cold pass p50 "
                      f"{ft['cold']['first_text_p50_s']:.2f} s (first request after start {ft['cold_first_request_s']:.2f} s), warm pass p50 "
                      f"{ft['warm']['first_text_p50_s']:.2f} s; first streamed answer text p50 cold {ft['cold']['composer_first_p50_s']} s / warm "
                      f"{ft['warm']['composer_first_p50_s']} s. The SLO uses the slower p50.",
                  f"<sub>Footnote: the in-process timer (chat eval, same process as the app, no network) gave "
                  f"{ft['_in_process_p50_s'] if ft['_in_process_p50_s'] is not None else 'n/a'} s; it is not used for the SLO.</sub>"]
    if args.reuse_live:
        c = json.loads((args.reuse_live / "slo_run_cost.json").read_text(encoding="utf-8")) if (args.reuse_live / "slo_run_cost.json").exists() else {}
        lines += ["", f"Judge metrics are recomputed from paid run `{args.reuse_live.name}` (per-case judge scores, same formulas; "
                      f"that run's answers + judge cost USD {c.get('usd', 0):.2f}); the offline capstone metrics and the tests were run "
                      "again now on the current code. No paid call was made for this report."]
    if args.live_judge:
        lines += ["", f"Model cost of this report's live calls (answers + judge, this process): {run_cost['calls']} calls, "
                      f"{run_cost['input_tokens']:,} input + {run_cost['output_tokens']:,} output tokens = USD {run_cost['usd']:.2f} "
                      "at the configured prices (LLM_INPUT/OUTPUT_USD_PER_1M)."]
        (ROOT / ".findoc" / "qa" / "slo_run_cost.json").write_text(json.dumps(run_cost), encoding="utf-8")
    if hl:
        lines += ["", "## Held-out judge cases (never used while changing the app)", "",
                  f"{hl['_cases']} cases from judge_set.v2 (split heldout). A large gap to the dev values above would show tuning to the dev set.", "",
                  "| Metric | Held-out | Dev |", "|---|---|---|"]
        for k in ("faithfulness", "answer_relevance", "context_precision", "recall", "llm_judge_confidence"):
            fmt = lambda v: "—" if v is None else f"{v:.3f}"
            lines.append(f"| {k} | {fmt(hl.get(k))} | {fmt((jl or {}).get(k))} |")
    if args.golden:
        lines += golden_section(args.golden)
    if args.load:
        lines += load_section(args.load, args.load_note, args.memory_note)
    lines += ["## Latency ADR (2026-11-12)", "",
              "**Decision.** Latency is three SLOs instead of the capstone's single \"≤ 2 s end to end\": time to first text "
              "≤ 2 s p50, fast answers (quotes, FX, gold, price history, calculators) ≤ 5 s p95, research answers "
              "(documents, web sources, multi-tool) ≤ 25 s p95.",
              "",
              "**Why.** A sourced research answer is at least one planning call, parallel tool calls (retrieval, filings, "
              "web search) and one composing call, each 1–10 s on Azure OpenAI; a single 2 s bound would force removing "
              "the sources or the verification that the other SLOs (faithfulness, attribution) require. Users judge "
              "responsiveness by the first visible text (streamed draft and stage messages), so that is held to 2 s; "
              "deterministic answers have no model call and are held to 5 s.",
              "",
              "**Consequences.** The offline capstone figure (end-to-end mean over fixture runs) is kept for reference "
              "but is not the release gate. Speed work targets the composer and tool fan-out (2026-11-12: mixed "
              "document + company question 25 s → 12.6 s).", ""]
    from capstone_sheet import progression_table
    lines += progression_table(args.stage, values)
    lines += ['', 'Limit values are configured settings verified against the policy text at runtime (pages found by content, conflicts flagged); scoring uses general features only.']
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    (ROOT / ".findoc" / "qa" / "slo_values.json").write_text(json.dumps(values, indent=1), encoding="utf-8")
    # MASTER RUN 4: the same numbers for the Admin console (last 5 runs), the only SLO source the app reads.
    from slo_json import write_json
    run = write_json(values, source)
    print(f"wrote backend/app/data/slo_report.json: {run['met']}/{run['total']} met")
    print(f"wrote {OUT.relative_to(ROOT)}: {passed}/{measured} measured pass")


if __name__ == "__main__":
    main()
