"""Run Investment Board questions against a running FinDoc API the way the app does: intent -> start -> poll
until the memo is written. Used by golden50_live.py (P3.4: score the Board's final memo, not the hand-off
message) and for the P7 proof runs with timings. Paid: each run is a real Board run. Tokens never printed.

  python scripts/evaluation/board_live.py --base https://findoc-api-vjie.onrender.com "₹10 lakh for 5 years, balanced: TCS, Infosys, Wipro"
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
TERMINAL = {"completed", "limited", "needs_review", "failed", "cancelled", "paused"}


def run_board(client: httpx.Client, base: str, tok: str, objective: str, *, document_id: str | None = None,
              timeout_s: float = 420, poll_s: float = 3) -> dict:
    h = {"Authorization": f"Bearer {tok}"}
    t0 = time.perf_counter()
    intent = client.post(f"{base}/api/board/intent", headers=h, json={"query": objective, "document_ids": [document_id] if document_id else [],
                         "scope_mode": "AUTO", "selected_document_id": document_id, "time_zone": "Asia/Kolkata"}).json()
    if not intent.get("investment") or intent.get("clarification"):
        return {"objective": objective, "ok": False, "stage": "intent", "detail": intent.get("clarification") or intent.get("detail") or "not an investment request",
                "latency_s": round(time.perf_counter() - t0, 1)}
    body = {"objective": objective, "source_mode": intent.get("source_mode") or "indian_market", "market_preferences": intent.get("market_preferences"),
            "document_ids": intent.get("document_ids") or [], "scope_mode": "AUTO", "selected_document_id": document_id,
            "risk_preference": intent.get("risk_preference") or "balanced", "holdings": intent.get("holdings") or []}
    if body["source_mode"] == "indian_market":
        body["document_ids"] = []
    started = client.post(f"{base}/api/board/runs", headers=h, json=body)
    if started.status_code >= 400:
        return {"objective": objective, "ok": False, "stage": "start", "detail": started.text[:300], "latency_s": round(time.perf_counter() - t0, 1)}
    run = started.json()
    rid, first_progress = run["run_id"], None
    while time.perf_counter() - t0 < timeout_s:
        time.sleep(poll_s)
        try:
            run = client.get(f"{base}/api/board/runs/{rid}", headers=h).json()
        except httpx.HTTPError:          # a dropped poll (proxy/deploy switchover) is retried; the run continues server-side
            continue
        state = run.get("state") or {}
        if first_progress is None and (state.get("plan") or state.get("progress")):
            first_progress = round(time.perf_counter() - t0, 1)
        if run.get("status") in TERMINAL:
            break
    state = run.get("state") or {}
    memo = state.get("memo") or {}
    return {"objective": objective, "ok": run.get("status") in ("completed", "limited"), "run_id": rid, "status": run.get("status"),
            "engine": state.get("engine") or (run.get("request") or {}).get("_engine"), "latency_s": round(time.perf_counter() - t0, 1),
            "first_progress_s": first_progress, "answer": memo.get("answer") or (run.get("summary") or {}).get("answer") or "",
            "view_label": memo.get("view_label"), "mix": memo.get("mix"), "agents": [a["id"] for a in memo.get("agents_used") or []],
            "skills": memo.get("skills_used"), "critic": state.get("critique"), "limits": (memo.get("limits") or [])[:4],
            "timeline": state.get("timeline"), "symbols": ((run.get("request") or {}).get("market_preferences") or {}).get("symbols"),
            # The memo's own evidence (golden-50 scores the memo, not the chat hand-off message).
            "charts": [k for k, v in (memo.get("charts") or {}).items() if v], "sources": memo.get("sources") or []}


def main():
    sys.path.insert(0, str(ROOT / "scripts" / "evaluation"))
    from golden50_live import token
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--document", default=None)
    ap.add_argument("--token-index", type=int, default=0)
    ap.add_argument("questions", nargs="+")
    args = ap.parse_args()
    tok = token(args.token_index) if args.token_index else token()
    rows = []
    with httpx.Client(timeout=httpx.Timeout(60, connect=20)) as client:
        for q in args.questions:
            row = run_board(client, args.base.rstrip("/"), tok, q, document_id=args.document)
            rows.append(row)
            print(json.dumps({k: row.get(k) for k in ("objective", "status", "engine", "latency_s", "first_progress_s", "view_label", "agents")}, ensure_ascii=False), flush=True)
            print("   ", (row.get("answer") or row.get("detail") or "")[:300].replace("\n", " "), flush=True)
    out = ROOT.parent / "FinDoc-eval-runs" / f"board-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "records.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Report:", out)


if __name__ == "__main__":
    main()
