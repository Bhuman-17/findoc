"""Live Ask FinDoc evaluation against the chat gold set (PAID: real Azure + provider calls).

Runs every case in evaluation/datasets/chat_front_door_gold.v1.json through the real
orchestrator in-process (Smart Context, the given user's own documents), then scores
route, tools, plain language, mentions, citations and latency.

Usage (from the repo root, API services such as Postgres and the MCP gateway running):
    PYTHONPATH=backend python scripts/evaluation/chat_live_eval.py --live --user-sub "auth0|..." \
        [--focus-document <document_id>] [--only quote-2,quote-3] [--out ../FinDoc-eval-runs]

--live is required: without it the script only prints the offline (no-model) smoke.
Reports go OUTSIDE the repo by default (../FinDoc-eval-runs/<timestamp>/). Nothing
secret is written: answers, routes, tools, timings and the critic summary only.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.evaluation import chat_eval  # noqa: E402


async def _ask(question: str, *, user_sub: str, conversation_id: str | None, focus: str | None):
    from app.db.scope import PRINCIPAL
    from app.services.orchestrator_service import orchestrator
    PRINCIPAL.set(user_sub)  # owner scope (RLS), as the authenticated API dependency sets it
    first: dict = {}
    started = time.perf_counter()

    def progress(stage, message, **meta):
        if stage == "draft" and "t" not in first:
            first["t"] = time.perf_counter() - started

    response = await orchestrator.analyze(
        message=question, user_sub=user_sub, conversation_id=conversation_id, company_name=None, fiscal_year=None,
        scope_mode="AUTO", route_override="AUTO",
        workspace_context={"focus": {"documentId": focus}} if focus else {}, progress=progress)
    return response.model_dump(mode="json"), time.perf_counter() - started, first.get("t")


async def run(args) -> dict:
    gold = chat_eval.load_gold(args.gold)
    # Same startup warm-up as the API (graphs + HTTPS connection, no completion), so the first
    # case measures a freshly restarted server rather than this script's own imports.
    from app.chat import warmup
    print(f"warm-up: {warmup.warm_up()}", flush=True)
    only = {x.strip() for x in (args.only or "").split(",") if x.strip()}
    records, conversations = [], {}
    for case in gold["cases"]:
        if only and case["id"] not in only:
            continue
        if case.get("requires_upload") and not args.has_upload:
            continue
        conversation_id = conversations.get(case.get("after")) if case.get("after") else None
        try:
            payload, latency, first = await _ask(case["question"], user_sub=args.user_sub,
                                                 conversation_id=conversation_id, focus=args.focus_document)
            conversations[case["id"]] = payload.get("conversation_id")
            rec = chat_eval.record_from_payload(case["id"], payload, latency_s=latency, first_text_s=first)
        except Exception as exc:  # recorded, never raised: one failure must not stop the run
            rec = {"id": case["id"], "route": None, "tools": [], "answer": "", "latency_s": None, "error": type(exc).__name__}
        records.append(rec)
        print(f"{case['id']:10} {rec.get('route')!s:10} {','.join(rec.get('tools') or []):40} {rec.get('latency_s')} s", flush=True)
    return {"records": records, "summary": chat_eval.summarize(gold, records)}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--live", action="store_true", help="Authorize paid model/provider calls.")
    p.add_argument("--user-sub", help="Auth0 subject of the test account whose documents are used.")
    p.add_argument("--focus-document", help="Document id 'open on screen' (Smart Context focus).")
    p.add_argument("--has-upload", action="store_true", help="The account has a processed upload: include document cases.")
    p.add_argument("--only", help="Comma-separated case ids.")
    p.add_argument("--gold", help="Gold set path (default: chat_front_door_gold.v1.json).")
    p.add_argument("--out", default=str(ROOT.parent / "FinDoc-eval-runs"), help="Report folder (outside the repo).")
    args = p.parse_args()
    if not args.live:
        gold = chat_eval.load_gold(args.gold)
        summary = chat_eval.summarize(gold, chat_eval.offline_records(gold))
        print("Offline smoke (no model calls; deterministic layers only). Use --live for the real evaluation.")
        print(chat_eval.markdown(summary))
        return 0
    if not args.user_sub:
        p.error("--user-sub is required with --live")
    result = asyncio.run(run(args))
    out = Path(args.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    (out / "records.json").write_text(json.dumps(result["records"], indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "summary.md").write_text(chat_eval.markdown(result["summary"]), encoding="utf-8")
    from app.services.llm_service import PROCESS_TOKENS
    from app.services.cost_ledger import cost_usd
    cost = {**PROCESS_TOKENS, "usd": round(cost_usd(PROCESS_TOKENS), 4)}
    (out / "cost.json").write_text(json.dumps(cost), encoding="utf-8")
    print(f"model cost: {cost['calls']} calls, USD {cost['usd']:.2f}", flush=True)
    print(chat_eval.markdown(result["summary"]))
    print(f"Report: {out}")
    return 0 if result["summary"]["failures"] == [] else 1


if __name__ == "__main__":
    raise SystemExit(main())
