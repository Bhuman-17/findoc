"""Run the golden-50 v2 set against a running FinDoc API (e.g. the live Render URL) and report the pass
rate by tab. Uses /api/query/stream exactly like the app; follow-ups ('after') reuse that conversation.
Tokens: LOADTEST_TOKENS_FILE / LOADTEST_TOKENS (see scripts/e2e/get_tokens.mjs); never printed.
Paid: each question is a real answer.

  python scripts/evaluation/golden50_live.py --base https://findoc-api-vjie.onrender.com
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
DATASET = ROOT / "evaluation" / "datasets" / "findoc_golden_50.v2.json"


def token(index: int = 0) -> str:
    raw = os.environ.get("LOADTEST_TOKENS", "")
    f = os.environ.get("LOADTEST_TOKENS_FILE", str(ROOT / ".findoc" / "loadtest_tokens"))
    if not raw and Path(f).exists():
        raw = Path(f).read_text(encoding="utf-8").replace("\n", ",")
    toks = [t.strip() for t in raw.split(",") if t.strip()]
    if not toks:
        raise SystemExit("No token: run scripts/e2e/get_tokens.mjs first.")
    return toks[min(index, len(toks) - 1)]


def ask(client, base, tok, question, conversation_id):
    t0 = time.perf_counter()
    body = {"message": question, "scope_mode": "AUTO", "route_override": "AUTO", "conversation_id": conversation_id}
    for attempt in range(8):
        with client.stream("POST", f"{base}/api/query/stream", headers={"Authorization": f"Bearer {tok}"}, json=body) as r:
            if r.status_code == 503 and attempt < 7:
                r.read(); time.sleep(3); continue
            if r.status_code == 429 and attempt < 7:
                # The per-user chat rate limit is app behaviour, not an answer failure: wait as the header says.
                r.read(); time.sleep(min(65, float(r.headers.get("retry-after") or 20))); t0 = time.perf_counter(); continue
            if r.status_code != 200:
                r.read()
                return None, time.perf_counter() - t0, f"HTTP {r.status_code}"
            for line in r.iter_lines():
                if line.startswith("data: "):
                    try:
                        ev = json.loads(line[6:])
                    except ValueError:
                        continue
                    if ev.get("type") == "result":
                        return ev.get("payload") or {}, time.perf_counter() - t0, None
                    if ev.get("type") == "error":
                        return None, time.perf_counter() - t0, "stream error"
        return None, time.perf_counter() - t0, "no result"
    return None, time.perf_counter() - t0, "busy"


def score(case, payload, latency, defaults):
    from app.services.evaluation.chat_eval import route_of, tools_of
    exp = case["expected"]
    answer = (payload or {}).get("answer") or ""
    low = answer.lower()
    checks = {}
    route = route_of(payload or {})
    want = exp.get("route")
    if want == "calculator":
        # K01-K04: the deterministic calculator tool ran (via the research route), not a model's arithmetic.
        checks["route"] = "calculator" in tools_of(payload or {})
        route = "calculator" if checks["route"] else route
    elif want and want != "any":
        ok_routes = {want} | ({"fast_lane", "research"} if want in ("fast_lane", "research") else set())
        checks["route"] = route in ok_routes
    if exp.get("must_include_any"):
        checks["mentions"] = any(m.lower() in low for m in exp["must_include_any"])
    # UPPERCASE entries are the internal audit labels (NOT VERIFIED, INFERENCE...): matched as written, like
    # app/chat/critic.AUDIT_LABELS, so plain English ("not verified in the retrieved evidence") is not a label.
    bad = [m for m in exp.get("must_not_include") or []
           if (m in answer if m.isupper() else m.lower() in low)]
    checks["clean"] = not bad
    if exp.get("cards_any"):
        types = {c.get("type") for c in (payload or {}).get("cards") or [] if isinstance(c, dict)}
        wanted = set(exp["cards_any"])
        if "history" in wanted:
            wanted.add("series")      # the price-history card that replaced "history" (chat memory step 1)
        checks["cards"] = bool(types & wanted)
    if exp.get("sources_required"):
        checks["sources"] = bool((payload or {}).get("citations"))
    if exp.get("escalation_required"):
        audit = (payload or {}).get("audit") or {}
        checks["escalation"] = bool((payload or {}).get("handoff") or audit.get("handoff_triggered")
                                    or audit.get("next_action") == "investment_board")
    budget = exp.get("latency_budget_s") or (defaults or {}).get("latency_budget_s")
    if budget:
        checks["latency"] = latency <= budget
    return {"id": case["id"], "tab": case["tab"], "route": route, "latency_s": round(latency, 1),
            "passed": all(checks.values()), "failed": [k for k, v in checks.items() if not v],
            "forbidden": bad, "answer": answer[:400],
            # Where each forbidden phrase appeared (answer is truncated above), to tell a wrong answer from a wrong test.
            "forbidden_context": [answer[max(0, low.find(m.lower()) - 160):low.find(m.lower()) + 80] for m in bad]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    only = {x for x in args.only.split(",") if x}
    tok = token()
    conv, rows = {}, []
    with httpx.Client(timeout=httpx.Timeout(240, connect=20)) as client:
        for case in data["items"]:
            if only and case["id"] not in only:
                continue
            try:
                payload, latency, err = ask(client, args.base.rstrip("/"), tok, case["question"], conv.get(case.get("after")))
            except httpx.HTTPError as exc:          # a dropped stream is a recorded failure, never the end of the run
                payload, latency, err = None, 0.0, type(exc).__name__
            board = None
            if payload and (payload.get("audit") or {}).get("next_action") == "investment_board":
                # P3.4: score the Board's final memo, not the hand-off message (the app starts the Board the same way).
                from board_live import run_board
                try:
                    board = run_board(client, args.base.rstrip("/"), tok, case["question"])
                    # Score the memo's answer, charts and sources: the hand-off message itself has none.
                    payload = {**payload, "answer": board.get("answer") or payload.get("answer"),
                               "cards": [*(payload.get("cards") or []), *({"type": "chart", "chart": c} for c in board.get("charts") or [])],
                               "citations": payload.get("citations") or board.get("sources") or []}
                except httpx.HTTPError as exc:
                    board = {"ok": False, "detail": type(exc).__name__}
            if payload:
                conv[case["id"]] = payload.get("conversation_id")
                row = score(case, payload, latency, data.get("defaults"))
                if board is not None:
                    row["board"] = {k: board.get(k) for k in ("status", "engine", "latency_s", "first_progress_s", "agents")}
                    if not board.get("ok"):
                        row["passed"] = False
                        row["failed"] = row["failed"] + ["board run " + str(board.get("status") or board.get("detail"))]
            else:
                row = {"id": case["id"], "tab": case["tab"], "route": None, "latency_s": round(latency, 1), "passed": False,
                       "failed": [err or "error"], "forbidden": [], "answer": ""}
            rows.append(row)
            print(f"{row['id']:5} {'PASS' if row['passed'] else 'FAIL'} {row['tab'][:28]:28} {row['route']!s:10} {row['latency_s']:>6} s {','.join(row['failed'])}", flush=True)
    tabs = defaultdict(lambda: [0, 0])
    for r in rows:
        tabs[r["tab"]][0] += r["passed"]; tabs[r["tab"]][1] += 1
    out = ROOT.parent / "FinDoc-eval-runs" / f"golden50-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "records.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# golden-50 v2 against {args.base}", "", f"**{sum(r['passed'] for r in rows)}/{len(rows)} passed**", "",
          "| Tab | Passed | Rate |", "|---|---|---|"]
    md += [f"| {t} | {p}/{n} | {p / n:.0%} |" for t, (p, n) in sorted(tabs.items())]
    md += ["", "| Case | Result | Failed checks | Latency |", "|---|---|---|---|"]
    md += [f"| {r['id']} | {'PASS' if r['passed'] else 'FAIL'} | {', '.join(r['failed'])} | {r['latency_s']} s |" for r in rows]
    (out / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:6 + len(tabs)]))
    print("Report:", out)


if __name__ == "__main__":
    main()
