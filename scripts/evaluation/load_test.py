"""Load test against a running FinDoc API (Step 5): N users asking mixed finance questions for M minutes,
plus an optional burst. Records task success rate, p50/p95 latency, errors, rate-limit (429) and busy
(503) replies, /api/live health during the run, and model tokens from each answer's audit.

Tokens: LOADTEST_TOKENS = comma-separated Auth0 access tokens (one per simulated user is ideal; one
token is reused round-robin). They are read from the environment and never printed or written.
Paid: every question is a real answer. Writes JSON next to --out and a Markdown section for SLO_REPORT.

  python scripts/evaluation/load_test.py --base https://findoc-api-vjie.onrender.com --users 6 --minutes 10 --burst 10
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import os
import random
import time
from pathlib import Path
from statistics import median

import httpx

QUESTIONS = [
    "USD to INR", "gold price today", "How is the market today?", "Give me Sensex progress chart",
    "What is Infosys trading at?", "Compare HDFC Bank and ICICI Bank share prices", "How does a SIP work?",
    "What is the EMI on a 50 lakh home loan at 8.5% for 20 years?", "Explain P/E ratio with an example",
    "Latest news on Infosys", "PPF maturity if I invest 1.5 lakh a year for 15 years at 7.1%",
    "What is the current RBI repo rate?", "Nifty 50 chart for the last 6 months", "What is an ETF?",
]


def p95(v):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))] if v else None


async def ask(client, base, token, question, stats):
    t0 = time.perf_counter()
    first = None
    try:
        async with client.stream("POST", f"{base}/api/query/stream", headers={"Authorization": f"Bearer {token}"},
                                 json={"message": question, "scope_mode": "AUTO", "route_override": "AUTO"}) as r:
            if r.status_code != 200:
                stats["status"][r.status_code] = stats["status"].get(r.status_code, 0) + 1
                await r.aread()
                return
            ok = False
            async for line in r.aiter_lines():
                if line.startswith("data: "):
                    if first is None:
                        first = time.perf_counter() - t0
                    try:
                        ev = json.loads(line[6:])
                    except ValueError:
                        continue
                    if ev.get("type") == "result":
                        ok = True
                        usage = ((ev.get("payload") or {}).get("audit") or {}).get("token_usage") or {}
                        stats["tokens"] += int(usage.get("total_tokens") or 0)
                    elif ev.get("type") == "error":
                        stats["status"]["stream_error"] = stats["status"].get("stream_error", 0) + 1
            if ok:
                stats["ok"] += 1
                stats["latency"].append(time.perf_counter() - t0)
                if first is not None:
                    stats["first"].append(first)
    except Exception as exc:  # recorded, never raised
        stats["status"][type(exc).__name__] = stats["status"].get(type(exc).__name__, 0) + 1
    finally:
        stats["sent"] += 1


async def user_loop(client, base, token, until, stats, think=(3, 8)):
    while time.time() < until:
        await ask(client, base, token, random.choice(QUESTIONS), stats)
        await asyncio.sleep(random.uniform(*think))


async def health_loop(client, base, until, stats):
    while time.time() < until:
        try:
            r = await client.get(f"{base}/api/live", timeout=10)
            stats["health"].append(r.status_code)
        except Exception:
            stats["health"].append(0)
        await asyncio.sleep(15)


def fresh():
    return {"sent": 0, "ok": 0, "latency": [], "first": [], "status": {}, "tokens": 0, "health": []}


def summary(name, stats, seconds):
    lat, first = stats["latency"], stats["first"]
    return {"phase": name, "seconds": round(seconds), "requests": stats["sent"], "succeeded": stats["ok"],
            "tsr": round(stats["ok"] / stats["sent"], 3) if stats["sent"] else None,
            "p50_s": round(median(lat), 2) if lat else None, "p95_s": round(p95(lat), 2) if lat else None,
            "first_text_p50_s": round(median(first), 2) if first else None,
            "non_200": stats["status"], "rate_limited_429": stats["status"].get(429, 0), "busy_503": stats["status"].get(503, 0),
            "health_checks": len(stats["health"]), "health_failures": sum(1 for h in stats["health"] if h != 200),
            "tokens": stats["tokens"]}


async def main(args):
    raw = os.environ.get("LOADTEST_TOKENS", "")
    token_file = os.environ.get("LOADTEST_TOKENS_FILE")         # e.g. .findoc/loadtest_tokens (git-ignored)
    if not raw and token_file and Path(token_file).exists():
        raw = Path(token_file).read_text(encoding="utf-8").replace("\n", ",")
    tokens = [t.strip() for t in raw.split(",") if t.strip()]
    if not tokens:
        raise SystemExit("Set LOADTEST_TOKENS (Auth0 access tokens, comma-separated); values are never printed.")
    pool = itertools.cycle(tokens)
    results = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=15)) as client:
        stats = fresh(); start = time.time(); until = start + args.minutes * 60
        await asyncio.gather(health_loop(client, args.base, until, stats),
                             *[user_loop(client, args.base, next(pool), until, stats) for _ in range(args.users)])
        results.append(summary(f"{args.users} users × {args.minutes} min", stats, time.time() - start))
        if args.burst:
            stats = fresh(); start = time.time()
            await asyncio.gather(*[ask(client, args.base, next(pool), random.choice(QUESTIONS), stats) for _ in range(args.burst)])
            results.append(summary(f"burst of {args.burst} at once", stats, time.time() - start))
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    md = ["| Phase | Requests | TSR | p50 | p95 | First text p50 | 429 | 503 busy | Other errors | Health failures | Tokens |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        other = {k: v for k, v in r["non_200"].items() if k not in (429, 503)}
        md.append(f"| {r['phase']} | {r['requests']} | {r['tsr']} | {r['p50_s']} s | {r['p95_s']} s | {r['first_text_p50_s']} s | "
                  f"{r['rate_limited_429']} | {r['busy_503']} | {other or 0} | {r['health_failures']}/{r['health_checks']} | {r['tokens']:,} |")
    out.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--users", type=int, default=6)
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--burst", type=int, default=10)
    ap.add_argument("--out", default=".findoc/qa/load_test.json")
    asyncio.run(main(ap.parse_args()))
