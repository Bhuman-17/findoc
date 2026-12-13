"""MASTER RUN 3 task 6: mixed load test - N users x M minutes, then a burst - across chat, Markets today, Portfolio
check-up, Compare companies and the Investment Board (heavy jobs go through the one-at-a-time queue), with an optional upload.

Per action: requests, success rate, p50/p95 seconds (heavy jobs: start-to-result), time spent waiting in line,
errors; plus /api/live health during the run. Paid: chat, Board and news calls are real.
  python scripts/evaluation/load_test_mix.py --base http://127.0.0.1:8111 --users 6 --minutes 10 --burst 10 --max-board 6
Authenticated steady users require distinct subjects via --tokens-file. No rate limits are changed.
--burst-user-slot selects an intentional single-user burst; only verified burst throttling can be expected.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import time
from pathlib import Path
from statistics import median

import httpx
from load_observation import CONTEXT, Recorder, RecordingClient, classify, distinct_tokens, scoped

CHAT = ["USD to INR", "gold price today", "How is the market today?", "What is Infosys trading at?",
        "Compare HDFC Bank and ICICI Bank share prices", "How does a SIP work?", "What is the EMI on a 50 lakh home loan at 8.5% for 20 years?",
        "Explain P/E ratio with an example", "What is the current RBI repo rate?", "Nifty 50 chart for the last 6 months", "What is an ETF?",
        "Where is Nifty 50 now?", "What is the gold price in India today per 10 grams?"]
PAIRS = [("TCS", "Infosys"), ("HDFC Bank", "ICICI Bank"), ("Maruti Suzuki", "Tata Motors"), ("Asian Paints", "Berger Paints"),
         ("Sun Pharma", "Cipla"), ("ITC", "Hindustan Unilever")]
PORTFOLIOS = [[{"name": "Reliance Industries", "amount": 200000}, {"name": "HDFC Bank", "amount": 150000}, {"name": "Infosys", "amount": 100000}],
              [{"name": "TCS", "amount": 100000}, {"name": "Wipro", "amount": 50000}, {"name": "ITC", "amount": 80000}, {"name": "Titan", "amount": 70000}],
              [{"name": "Larsen & Toubro", "quantity": 10}, {"name": "SBI", "quantity": 50}, {"name": "Nippon India ETF Gold BeES", "amount": 50000}]]
BOARD = ["₹5 lakh for 3 years, balanced: Infosys, TCS", "₹8 lakh for 5 years, careful: ITC, Nestle India", "₹10 lakh for 7 years, bold: Trent, Titan"]
WEIGHTS = [("chat", 50), ("markets", 20), ("portfolio", 12), ("compare", 12), ("board", 6)]


def p95(v):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))] if v else None


def fresh():
    return {k: {"sent": 0, "ok": 0, "lat": [], "queue": [], "err": {}} for k, _ in WEIGHTS} | {"_health": [], "_board_runs": 0}


def err(stats, kind, label):
    stats[kind]["err"][label] = stats[kind]["err"].get(label, 0) + 1


async def chat(c, base, stats):
    t0 = time.perf_counter()
    async with c.stream("POST", f"{base}/api/query/stream", json={"message": random.choice(CHAT), "scope_mode": "AUTO", "route_override": "AUTO"}) as r:
        if r.status_code != 200:
            await r.aread(); return err(stats, "chat", r.status_code)
        async for line in r.aiter_lines():
            if line.startswith('data: '):
                message = json.loads(line[6:])
                if message.get('type') == 'error':
                    if stats.get('_recorder'):
                        stats['_recorder'].answer_result(r, False, 'stream_error')
                    return err(stats, 'chat', 'stream_error')
            if line.startswith("data: ") and '"type": "result"' in line.replace('"type":"result"', '"type": "result"'):
                payload = json.loads(line[6:]).get('payload') or {}
                bad = payload.get('ok') is False or bool(payload.get('error')) or not str(payload.get('answer') or '').strip()
                if stats.get('_recorder'):
                    stats['_recorder'].answer_result(r, not bad, 'flagged_or_empty_answer' if bad else None)
                if bad:
                    return err(stats, 'chat', 'failed_answer')
                stats["chat"]["ok"] += 1; stats["chat"]["lat"].append(time.perf_counter() - t0); return
    err(stats, "chat", "no result")


async def markets(c, base, stats):
    t0 = time.perf_counter()
    r = await c.get(f"{base}/api/markets/today")
    if r.status_code == 200 and r.json().get("cards"):
        stats["markets"]["ok"] += 1; stats["markets"]["lat"].append(time.perf_counter() - t0)
    else:
        err(stats, "markets", r.status_code)


async def page_job(c, base, stats, kind, start):
    t0 = time.perf_counter()
    r = await start()
    if r.status_code != 202:
        return err(stats, kind, r.status_code)
    jid, queued_since, waited = r.json()["job_id"], None, 0.0
    while time.perf_counter() - t0 < 600:
        await asyncio.sleep(1.5)
        j = (await c.get(f"{base}/api/pages/jobs/{jid}")).json()
        if j.get("status") == "queued":
            queued_since = queued_since or time.perf_counter()
        elif queued_since:
            waited += time.perf_counter() - queued_since; queued_since = None
        if j.get("status") in ("completed", "failed", "stopped"):
            if j["status"] == "completed":
                stats[kind]["ok"] += 1; stats[kind]["lat"].append(time.perf_counter() - t0); stats[kind]["queue"].append(waited)
            else:
                err(stats, kind, j["status"])
            return
    err(stats, kind, "timeout")


async def board(c, base, stats, cap):
    stats["_board_runs"] += 1
    t0 = time.perf_counter()
    q = random.choice(BOARD)
    intent = (await c.post(f"{base}/api/board/intent", json={"query": q, "document_ids": [], "scope_mode": "AUTO"})).json()
    if not intent.get("investment") or intent.get("clarification"):
        return err(stats, "board", "intent")
    body = {"objective": q, "source_mode": "indian_market", "market_preferences": intent.get("market_preferences"), "document_ids": [],
            "scope_mode": "AUTO", "risk_preference": intent.get("risk_preference") or "balanced", "holdings": []}
    r = await c.post(f"{base}/api/board/runs", json=body)
    if r.status_code >= 400:
        return err(stats, "board", r.status_code)
    rid, queued_since, waited = r.json()["run_id"], None, 0.0
    while time.perf_counter() - t0 < 900:
        await asyncio.sleep(3)
        run = (await c.get(f"{base}/api/board/runs/{rid}")).json()
        if run.get("status") == "queued":
            queued_since = queued_since or time.perf_counter()
        elif queued_since:
            waited += time.perf_counter() - queued_since; queued_since = None
        if run.get("status") in ("completed", "limited", "needs_review", "failed", "cancelled"):
            if run["status"] in ("completed", "limited", "needs_review"):
                stats["board"]["ok"] += 1; stats["board"]["lat"].append(time.perf_counter() - t0); stats["board"]["queue"].append(waited)
            else:
                err(stats, "board", run["status"])
            return
    err(stats, "board", "timeout")


async def one(c, base, stats, cap):
    kind = random.choices([k for k, _ in WEIGHTS], weights=[w for _, w in WEIGHTS])[0]
    if kind == "board" and stats["_board_runs"] >= cap:
        kind = "chat"                                  # Board cap reached: count the substitute as chat
    stats[kind]["sent"] += 1
    try:
        if kind == "chat":
            await chat(c, base, stats)
        elif kind == "markets":
            await markets(c, base, stats)
        elif kind == "portfolio":
            await page_job(c, base, stats, "portfolio", lambda: c.post(f"{base}/api/portfolio/checkup",
                                                                      json={"holdings": random.choice(PORTFOLIOS), "risk": random.choice(["low", "medium", "high"])}))
        elif kind == "compare":
            a, b = random.choice(PAIRS)
            await page_job(c, base, stats, "compare", lambda: c.post(f"{base}/api/compare/companies", json={"a": {"name": a}, "b": {"name": b}}))
        else:
            await board(c, base, stats, cap)
    except Exception as exc:
        err(stats, kind, type(exc).__name__)


async def user(c, base, until, stats, cap):
    while time.time() < until:
        await one(c, base, stats, cap)
        await asyncio.sleep(random.uniform(3, 8))


async def health(c, base, until, stats):
    while time.time() < until:
        try:
            stats["_health"].append((await c.get(f"{base}/api/live", timeout=10)).status_code)
        except Exception:
            stats["_health"].append(0)
        await asyncio.sleep(10)


def table(name, stats, seconds):
    rows = []
    for k, _ in WEIGHTS:
        s = stats[k]
        if not s["sent"]:
            continue
        rows.append({"phase": name, "action": k, "requests": s["sent"], "succeeded": s["ok"],
                     "success_rate": round(s["ok"] / s["sent"], 3), "p50_s": round(median(s["lat"]), 1) if s["lat"] else None,
                     "p95_s": round(p95(s["lat"]), 1) if s["lat"] else None,
                     "queue_wait_p50_s": round(median(s["queue"]), 1) if s["queue"] else None,
                     "queue_wait_max_s": round(max(s["queue"]), 1) if s["queue"] else None, "errors": s["err"]})
    h = stats["_health"]
    return rows, {"phase": name, "seconds": round(seconds), "health_checks": len(h), "health_failures": sum(1 for x in h if x != 200)}


async def upload_once(c, base, path, delay, result):
    """MASTER RUN 4 Phase 4: one small upload during the steady phase, polled to the end of ingestion."""
    await asyncio.sleep(delay)
    t0 = time.time()
    try:
        r = await c.post(f"{base}/api/documents/upload", files={"file": (Path(path).name, Path(path).read_bytes(), "application/pdf")})
        job = r.json().get("job_id")
        status = "queued"
        while time.time() - t0 < 600 and status not in ("completed", "failed", "error", "cancelled"):
            await asyncio.sleep(3)
            status = (await c.get(f"{base}/api/documents/ingestion/{job}")).json().get("status")
        result.update(status=status, seconds=round(time.time() - t0, 1), ok=status == "completed")
    except Exception as exc:
        result.update(status=type(exc).__name__, seconds=round(time.time() - t0, 1), ok=False)


async def memory(pid, stop, out, base=None, sample_file=None, origin_s=None, interval_s=2):
    """Retain RSS, lifetime peak RSS and private bytes at every scheduled interval.

    Baseline completion precedes workload launch. Native counters avoid a new
    PowerShell process (and its CPU/memory cost) for every observation.
    """
    from process_memory import process_memory
    def mb():return process_memory(pid)
    started = time.monotonic() if origin_s is None else origin_s
    out['observations'] = []
    def retain(value):
        point = {'elapsed_s': round(time.monotonic() - started, 3), **value,
                 'phase': out.get('_phase', 'unrecorded')}
        out['observations'].append(point)
        if sample_file:
            with Path(sample_file).open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(point) + '\n')
    initial = await asyncio.to_thread(mb)
    out['idle_mb'] = initial['private_mb']; out['peak_mb'] = out['idle_mb']
    out['idle_rss_mb'] = initial['rss_mb']; out['peak_rss_mb'] = initial['peak_rss_mb']
    out['samples'] = 1; out['sample_errors'] = 0
    retain(initial)
    if out.get('_ready') is not None:out['_ready'].set()
    deadline = time.monotonic() + interval_s
    while not stop.is_set():
        await asyncio.sleep(max(0, deadline - time.monotonic()))
        if stop.is_set():
            break
        try:
            value = await asyncio.to_thread(mb)
            out["peak_mb"] = max(out["peak_mb"], value['private_mb']); out["samples"] += 1
            out['peak_rss_mb'] = max(out['peak_rss_mb'], value['peak_rss_mb'])
            retain(value)
        except Exception:
            out["sample_errors"] += 1         # a failed sample is not a restart; restarts are checked by PID after the run
        deadline += interval_s


async def main(a):
    if a.users < 1:
        raise ValueError('At least one steady user is required')
    burst_slot = getattr(a, 'burst_user_slot', None)
    if burst_slot is not None and not 0 <= burst_slot < a.users:
        raise ValueError('Burst user slot must identify a configured steady user')
    out_rows, out_health = [], []
    up, mem, stop = {}, {}, asyncio.Event()
    output = Path(a.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() or output.with_suffix('.memory.jsonl').exists():
        raise ValueError('Load evidence already exists; choose a new output path')
    token_file = getattr(a, 'tokens_file', None)
    sessions_per_identity = getattr(a, 'sessions_per_identity', 1)
    if sessions_per_identity < 1 or a.users % sessions_per_identity:
        raise ValueError('Concurrent sessions must divide evenly across identities')
    identities = a.users // sessions_per_identity
    tokens = distinct_tokens(Path(token_file).read_text(encoding='utf-8'), identities) if token_file else []
    recorder = Recorder(output.with_suffix('.requests.jsonl'), tokens)
    async def authorize(request):
        if tokens:
            context = CONTEXT.get() or {}
            index = context.get('session')
            request.headers['Authorization'] = 'Bearer ' + tokens[0 if index is None else index % len(tokens)][1]
    hooks = {'request': [recorder.request, authorize], 'response': [recorder.response]}
    if a.server_pid:                                    # warm up once, then take the idle reading
        async with RecordingClient(recorder=recorder, timeout=60, event_hooks=hooks) as w:
            response = await w.get(f"{a.base}/api/live")
            response.raise_for_status()
            warm = response.json().get('warmup') or {}
            mem['warmup_snapshot'] = {'done': warm.get('done'), 'duration_ms': warm.get('duration_ms')}
        await asyncio.sleep(5)
    mem_task = None
    async with RecordingClient(recorder=recorder, timeout=httpx.Timeout(180, connect=15), event_hooks=hooks) as c:
        for index in range(len(tokens)):
            response = await scoped('preflight', index, c.get, f'{a.base}/api/documents')
            response.raise_for_status()
        if a.server_pid:
            mem['_phase'] = 'idle_after_warmup'
            mem['_ready'] = asyncio.Event()
            mem_task = asyncio.create_task(memory(a.server_pid, stop, mem, sample_file=output.with_suffix('.memory.jsonl'), origin_s=recorder.started, interval_s=getattr(a, 'memory_interval_s', 2)))
            ready_task = asyncio.create_task(mem['_ready'].wait())
            done, _ = await asyncio.wait([ready_task, mem_task], return_when=asyncio.FIRST_COMPLETED)
            if mem_task in done:
                ready_task.cancel()
                await mem_task  # baseline failure stops traffic, never hangs waiting for readiness
                raise RuntimeError('Memory sampler stopped before load')
            mem.pop('_ready')
            mem['_phase'] = 'steady'
            mem['steady_phase_started_s'] = round(time.monotonic() - recorder.started, 3)
        stats = fresh(); stats['_recorder'] = recorder; t0 = time.time(); until = t0 + a.minutes * 60
        extra = [scoped('steady-upload', 0, upload_once, c, a.base, a.upload, 60, up)] if a.upload else []
        await asyncio.gather(scoped('steady-health', None, health, c, a.base, until, stats), *[scoped('steady', i, user, c, a.base, until, stats, a.max_board) for i in range(a.users)], *extra)
        phase_name = f'{identities} users x {sessions_per_identity} concurrent sessions x {a.minutes:g} min' if sessions_per_identity > 1 else f'{a.users} users x {a.minutes:g} min'
        r, h = table(phase_name, stats, time.time() - t0); out_rows += r; out_health.append(h)
        if a.burst:
            if a.server_pid:
                mem['_phase'] = 'burst'
                mem['burst_phase_started_s'] = round(time.monotonic() - recorder.started, 3)
            stats = fresh(); stats['_recorder'] = recorder; t0 = time.time()
            stats["_board_runs"] = a.max_board          # the burst is chat/markets/pages; no new Board runs
            done = asyncio.Event()
            async def watch():
                while not done.is_set():
                    try:
                        stats["_health"].append((await c.get(f"{a.base}/api/live", timeout=10)).status_code)
                    except Exception:
                        stats["_health"].append(0)
                    await asyncio.sleep(5)
            w = asyncio.create_task(scoped('burst-health', None, watch))
            await asyncio.gather(*[scoped('burst', burst_slot if burst_slot is not None else i % a.users, one, c, a.base, stats, a.max_board) for i in range(a.burst)])
            done.set(); await w
            r, h = table(f"burst of {a.burst} at once", stats, time.time() - t0); out_rows += r; out_health.append(h)
    stop.set()
    if mem_task:
        await mem_task
    if mem:
        mem["delta_mb"] = round(mem["peak_mb"] - mem["idle_mb"], 1)
        mem['rss_growth_mb'] = mem['peak_rss_mb'] - mem['idle_rss_mb']
    mem.pop('_phase', None)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"rows": out_rows, "health": out_health, "upload": up, "memory": mem,
        'topology': {'users': identities, 'sessions_per_user': sessions_per_identity, 'concurrent_sessions': a.users},
        'recording': {'monotonic_origin_s': recorder.started, 'started_utc': recorder.started_utc},
        'request_diagnostics': classify(recorder.events), 'request_events_file': str(recorder.path)}, indent=1), encoding="utf-8")
    md = ["| Phase | Action | Requests | Success | p50 | p95 | Queue wait p50 / max | Errors |", "|---|---|---|---|---|---|---|---|"]
    md += [f"| {r['phase']} | {r['action']} | {r['requests']} | {r['success_rate']:.0%} | {r['p50_s']} s | {r['p95_s']} s | "
           f"{r['queue_wait_p50_s'] if r['queue_wait_p50_s'] is not None else '–'} / {r['queue_wait_max_s'] if r['queue_wait_max_s'] is not None else '–'} s | {r['errors'] or 0} |"
           for r in out_rows]
    md += ["", "| Phase | Duration | /api/live checks | Failures |", "|---|---|---|---|"]
    md += [f"| {h['phase']} | {h['seconds']} s | {h['health_checks']} | {h['health_failures']} |" for h in out_health]
    if up:
        md += ["", f"Upload during the run: {up.get('status')} in {up.get('seconds')} s."]
    if mem:
        md += [f"Server memory (private bytes): idle {mem['idle_mb']} MB, peak {mem['peak_mb']} MB, +{mem['delta_mb']} MB "
               f"({mem.get('samples')} samples, {mem.get('sample_errors')} failed samples)."]
    diagnosis = classify(recorder.events)
    md += ['', f"Verified single-user burst throttles (expected): {diagnosis['expected_burst_throttles']}; "
           f"unexpected HTTP429: {diagnosis['unexpected_429']} (normal traffic: {diagnosis['normal_traffic_429']}); "
           f"other HTTP errors: {diagnosis['other_http_errors']}. Raw HTTP counts above are retained unchanged.",
           f"Content-free request events: {recorder.path}; timestamped memory samples: {output.with_suffix('.memory.jsonl')}."]
    Path(a.out).with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--users", type=int, default=6)
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--burst", type=int, default=10)
    ap.add_argument("--max-board", type=int, default=6)
    ap.add_argument("--out", default=".findoc/qa/load_test_mix.json")
    ap.add_argument("--upload", help="one small PDF uploaded during the steady phase (Phase 4)")
    ap.add_argument("--server-pid", type=int, help="server process id for Windows private-byte memory samples")
    ap.add_argument('--tokens-file', help='Access-token file: requires one distinct verified subject per steady user; values are never logged')
    ap.add_argument('--burst-user-slot', type=int, help='Explicit single-session burst; raw 429s retained and verified protective throttles separately classified')
    ap.add_argument('--sessions-per-identity', type=int, default=1, help='Explicit shared-account topology; e.g. 6 sessions with value 2 use 3 distinct subjects')
    ap.add_argument('--memory-interval-s', type=float, default=2, help='Pause between retained memory readings')
    asyncio.run(main(ap.parse_args()))
