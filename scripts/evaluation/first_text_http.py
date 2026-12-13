"""Phase 2b: first text measured client-side — end-to-end HTTP to /api/query/stream on a running server.

First text = the first visible text the browser receives (a draft event with text: the restatement or the streamed
answer). Also reported: the first streamed answer text (composer) and the full answer time. "Cold" = the first request
after a server start (start the server just before this script); "warm" = the same questions asked again.
Paid: one answer per request. Usage: python scripts/evaluation/first_text_http.py --api http://127.0.0.1:8112 --out <json>
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from statistics import median

import httpx

QUESTIONS = ["What is a SIP?", "What is the single-issuer limit in the investment policy?", "Latest price of Infosys",
             "How long must AML/KYC screening logs be retained?", "Compare HDFC Bank and ICICI Bank share prices",
             "What is the EMI on a 50 lakh home loan at 8.5% for 20 years?", "What does the escalation matrix say about LCR breaches?",
             "Explain the Sharpe ratio", "What are the risk classification tiers?", "Give me a simple example of rupee-cost averaging"]


def ask(c: httpx.Client, q: str) -> dict:
    t0 = time.perf_counter()
    first = composer = None
    with c.stream("POST", "/api/query/stream", json={"message": q, "scope_mode": "AUTO", "route_override": "AUTO"}) as r:
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            ev = json.loads(line[6:])
            now = time.perf_counter() - t0
            if ev.get("type") == "draft" and (ev.get("text") or ev.get("delta")):
                first = first if first is not None else now
                if not ev.get("restate") and composer is None:
                    composer = now
            if ev.get("type") in ("result", "error"):
                return {"question": q, "first_text_s": round(first if first is not None else now, 3),
                        "composer_first_s": round(composer, 3) if composer is not None else None,
                        "total_s": round(now, 3), "ok": ev.get("type") == "result"}
    return {"question": q, "first_text_s": None, "composer_first_s": None, "total_s": round(time.perf_counter() - t0, 3), "ok": False}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8112")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    with httpx.Client(base_url=args.api, timeout=httpx.Timeout(240, connect=10)) as c:
        cold = [ask(c, q) for q in QUESTIONS]
        warm = [ask(c, q) for q in QUESTIONS]

    def summary(rows):
        f = [r["first_text_s"] for r in rows if r["first_text_s"] is not None]
        comp = [r["composer_first_s"] for r in rows if r["composer_first_s"] is not None]
        return {"first_text_p50_s": round(median(f), 3) if f else None, "first_text_max_s": max(f) if f else None,
                "composer_first_p50_s": round(median(comp), 3) if comp else None, "total_p50_s": round(median(r["total_s"] for r in rows), 2),
                "ok": sum(r["ok"] for r in rows), "n": len(rows)}
    out = {"method": "client-side HTTP /api/query/stream; first visible text event", "cold_first_request_s": cold[0]["first_text_s"],
           "cold": summary(cold), "warm": summary(warm), "rows": {"cold": cold, "warm": warm}}
    Path(args.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("cold_first_request_s", "cold", "warm")}, indent=1))


if __name__ == "__main__":
    main()
