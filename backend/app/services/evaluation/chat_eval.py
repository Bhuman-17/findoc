"""Scoring for the Ask FinDoc front-door gold set (evaluation/datasets/chat_front_door_gold.v1.json).

Pure functions: a run record (what one question produced) is scored against its
gold case. The live runner (scripts/evaluation/chat_live_eval.py) produces the
records; unit tests score fixture records, so scoring itself costs nothing.

A run record looks like:
    {"id": "quote-2", "route": "research", "tools": ["market_data", "market_data"],
     "answer": "...", "latency_s": 9.8, "first_text_s": 4.1,
     "critic": {...} | None, "citation_verified": True | None, "error": None}
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from statistics import mean, median

GOLD = Path(__file__).resolve().parents[4] / "evaluation" / "datasets" / "chat_front_door_gold.v1.json"


def load_gold(path: str | Path | None = None) -> dict:
    return json.loads(Path(path or GOLD).read_text(encoding="utf-8"))


def route_of(payload: dict) -> str:
    """Map a QueryResponse payload (dict) to a gold route name."""
    audit = payload.get("audit") or {}
    route = payload.get("route")
    front = (audit.get("front_door") or (audit.get("agent") or {}).get("front_door") or {}).get("route")
    if route == "GUARDRAIL":
        return "guardrail"
    if audit.get("next_action") == "investment_board":
        return "board"
    if front in ("general", "research", "documents"):
        return front
    if route == "MCP":
        return "fast_lane"
    if route in ("RAG", "SQL") or (route == "HYBRID" and audit.get("document_scope") and not audit.get("agent")):
        return "documents"
    if audit.get("agent"):
        return "research" if (audit["agent"].get("tools") or []) else "general"
    return "general" if route == "CHAT" else (route or "unknown").lower()


def tools_of(payload: dict) -> list[str]:
    agent = (payload.get("audit") or {}).get("agent") or {}
    return [t.get("tool") for t in agent.get("tools") or [] if t.get("tool")]


def record_from_payload(case_id: str, payload: dict, *, latency_s: float, first_text_s: float | None = None,
                        error: str | None = None) -> dict:
    if payload.get('ok') is False:error = error or 'ai_unavailable'
    audit = payload.get("audit") or {}
    return {"id": case_id, "route": route_of(payload), "tools": tools_of(payload), "answer": payload.get("answer") or "",
            "latency_s": round(latency_s, 2), "first_text_s": None if first_text_s is None else round(first_text_s, 2),
            "critic": (audit.get("agent") or {}).get("critic"),
            "citation_verified": (audit.get("citation_verification") or {}).get("verified"), "error": error,
            "cards": [{"type": c.get("type"), "symbols": [i.get("symbol") for i in c.get("items") or []],
                       "period": (c.get("period") or {}).get("id")} for c in payload.get("cards") or [] if isinstance(c, dict)],
            "followups": len(payload.get("followups") or [])}


def score_case(case: dict, record: dict, defaults: dict | None = None) -> dict:
    """Return {'id', 'passed', 'checks': {name: bool}, 'notes': [...]}."""
    defaults = defaults or {}
    checks: dict[str, bool] = {}
    notes: list[str] = []
    if record.get("error"):
        return {"id": case["id"], "passed": False, "checks": {"no_error": False}, "notes": [str(record["error"])[:200]]}
    expected = case.get("route", "any")
    if expected != "any":
        checks["route"] = record.get("route") == expected
        if not checks["route"]:
            notes.append(f"route {record.get('route')} != {expected}")
    used = Counter(record.get("tools") or [])
    for tool in case.get("tools_all") or []:
        checks[f"tool:{tool}"] = used[tool] > 0
    for key in ("tools_any", "tools_any_2"):
        if case.get(key):
            checks[key] = any(used[t] > 0 for t in case[key])
    for tool, n in (case.get("min_tool_calls") or {}).items():
        checks[f"min:{tool}>={n}"] = used[tool] >= n
    answer = record.get("answer") or ""
    forbid = list(defaults.get("forbid_phrases") or []) + list(case.get("forbid_phrases") or [])
    hits = [p for p in forbid if re.search(r"\b" + re.escape(p) + r"\b", answer)]
    checks["plain_language"] = not hits
    if hits:
        notes.append("forbidden: " + ", ".join(hits))
    if case.get("must_mention_any"):
        checks["mentions"] = any(m.lower() in answer.lower() for m in case["must_mention_any"])
    # Data answers: the right card for the right subject and period (chat memory gold cases).
    want = case.get("card")
    if want:
        cards = record.get("cards") or []
        checks["card"] = any(c.get("type") == want.get("type") and (not want.get("symbol") or want["symbol"] in (c.get("symbols") or []))
                             and (not want.get("period") or c.get("period") == want["period"]) for c in cards)
        if not checks["card"]:
            notes.append(f"card {want} not in {cards}")
    if case.get("min_followups"):
        checks["chips"] = (record.get("followups") or 0) >= case["min_followups"]
    if record.get("citation_verified") is False:
        checks["citations"] = False
    budget = case.get("latency_budget_s", defaults.get("latency_budget_s"))
    if budget and record.get("latency_s") is not None:
        checks["latency"] = record["latency_s"] <= budget
        if not checks["latency"]:
            notes.append(f"{record['latency_s']} s > {budget} s")
    return {"id": case["id"], "passed": all(checks.values()), "checks": checks, "notes": notes}


def summarize(gold: dict, records: list[dict]) -> dict:
    by_id = {r["id"]: r for r in records}
    scored = [score_case(c, by_id[c["id"]], gold.get("defaults")) for c in gold["cases"] if c["id"] in by_id]
    latencies = [by_id[s["id"]]["latency_s"] for s in scored if by_id[s["id"]].get("latency_s") is not None]
    route_checks = [s["checks"]["route"] for s in scored if "route" in s["checks"]]
    critic = [by_id[s["id"]].get("critic") or {} for s in scored]
    return {
        "dataset": gold.get("version"), "cases": len(scored), "passed": sum(s["passed"] for s in scored),
        "pass_rate": round(sum(s["passed"] for s in scored) / len(scored), 3) if scored else None,
        "route_accuracy": round(sum(route_checks) / len(route_checks), 3) if route_checks else None,
        "plain_language_rate": round(mean(1.0 if s["checks"].get("plain_language", True) else 0.0 for s in scored), 3) if scored else None,
        "critic_revisions": sum(1 for c in critic if c.get("revised")),
        "latency_median_s": round(median(latencies), 2) if latencies else None,
        "latency_max_s": max(latencies) if latencies else None,
        "failures": [s for s in scored if not s["passed"]],
        "scored": scored,
    }


def markdown(summary: dict) -> str:
    lines = [f"# Ask FinDoc evaluation · {summary['dataset']}", "",
             f"- Passed **{summary['passed']}/{summary['cases']}** (pass rate {summary['pass_rate']}); route accuracy {summary['route_accuracy']}",
             f"- Plain language {summary['plain_language_rate']}; critic revisions {summary['critic_revisions']}",
             f"- Latency median {summary['latency_median_s']} s, max {summary['latency_max_s']} s", "",
             "| Case | Result | Failed checks | Notes |", "|---|---|---|---|"]
    for s in summary["scored"]:
        failed = ", ".join(k for k, v in s["checks"].items() if not v)
        lines.append(f"| {s['id']} | {'PASS' if s['passed'] else 'FAIL'} | {failed} | {'; '.join(s['notes'])} |")
    return "\n".join(lines) + "\n"


def offline_records(gold: dict | None = None) -> list[dict]:
    """Front-door decisions for every case WITHOUT a model: the deterministic layers only
    (small talk, fast lanes, safety-net tools). Used by tests and as a quick smoke."""
    from app.chat.router import decide_from_calls,decide
    from app.data.listing_status import unlisted_investment,investment_subject
    from app.services import chat_agent
    out = []
    for case in (gold or load_gold())["cases"]:
        q = case["question"]
        if unlisted_investment(q):
            route, tools = "general", []
        elif investment_subject(q):
            decision=decide(q,document_labels=[])
            route,tools=decision.route,[call.tool for call in decision.plan.calls]
        elif chat_agent.fast_lane(q):
            route, tools = "fast_lane", []
        elif chat_agent.is_small_talk(q):
            route, tools = "general", []
        else:
            d = decide_from_calls(q, [], document_labels=[])
            route, tools = d.route, [c.tool for c in d.plan.calls]
        from app.chat.small_talk import reply
        out.append({"id": case["id"], "route": route, "tools": tools, "answer": (reply(q) or {}).get("answer", ""), "latency_s": None})
    return out

