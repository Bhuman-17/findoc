"""Cost ledger (Step 6): model tokens and cost per request and per user, and a daily token budget.

Source of truth: QueryAudit rows (one per answered question), which already carry user_sub, route,
latency and audit.token_usage. No prompt or answer text is read here. Cost = tokens × configured
prices (LLM_INPUT_USD_PER_1M / LLM_OUTPUT_USD_PER_1M, defaults = OpenAI gpt-5.4-mini list price,
USD 0.75 input / 4.50 output per 1M tokens; check against the invoice) converted to rupees at USD_INR_RATE, or the live FX rate when 0.
DAILY_TOKEN_BUDGET = tokens per user per IST day (0 = no budget).
"""
from __future__ import annotations

import hashlib
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))
BUDGET_MESSAGE = ("You've reached today's question allowance on this demo. It resets at midnight India time; "
                  "please come back tomorrow, or ask an admin to raise your limit.")
_FX = {"rate": None, "at": 0.0}


def cost_usd(usage: Optional[dict]) -> float:
    from app.core.settings import settings
    u = usage or {}
    return (int(u.get("input_tokens") or 0) * settings.llm_input_usd_per_1m
            + int(u.get("output_tokens") or 0) * settings.llm_output_usd_per_1m) / 1_000_000


def usd_inr() -> Optional[float]:
    """Configured rate, else the live USD/INR rate from the market gateway (cached 6 h); None if unknown."""
    from app.core.settings import settings
    if settings.usd_inr_rate:
        return float(settings.usd_inr_rate)
    if _FX["rate"] and time.time() - _FX["at"] < 6 * 3600:
        return _FX["rate"]
    try:
        import asyncio
        from app.services.mcp_service import financial_mcp
        data = asyncio.run(financial_mcp._get("/tools/fx", {"base": "USD", "quote": "INR"}))
        rate = float(data.get("rate"))
        if rate > 0:
            _FX.update(rate=rate, at=time.time())
            return rate
    except Exception:
        pass
    return None


def _day_start() -> datetime:
    now = datetime.now(IST)
    return now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def tokens_today(user_sub: str) -> int:
    from sqlalchemy import select
    from app.db.models import QueryAudit
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        rows = db.execute(select(QueryAudit.details["token_usage"]).where(
            QueryAudit.user_sub == user_sub, QueryAudit.created_at >= _day_start())).all()
    return sum(int((r[0] or {}).get("total_tokens") or 0) for r in rows if isinstance(r[0], dict))


def over_budget(user_sub: str) -> bool:
    from app.core.settings import settings
    if not settings.daily_token_budget or not user_sub:
        return False
    try:
        return tokens_today(user_sub) >= settings.daily_token_budget
    except Exception:
        return False          # the ledger is an allowance, never a reason to fail a question


def pseudonym(user_sub: str) -> str:
    return "user-" + hashlib.sha256(str(user_sub).encode()).hexdigest()[:8]


def groups_from_rows(rows: list) -> list[dict]:
    """(user_sub, created_at, token_usage) rows -> the same per-user/today groups findoc_admin_usage() returns."""
    today = _day_start()
    out = []
    for sub, created, usage in rows:
        u = usage if isinstance(usage, dict) else {}
        out.append({"user_key": pseudonym(sub), "requests": 1,
                    "is_today": bool(created and (created if created.tzinfo else created.replace(tzinfo=timezone.utc)) >= today),
                    **{k: int(u.get(k) or 0) for k in ("input_tokens", "output_tokens", "total_tokens")}})
    return out


def totals(rows: list) -> dict:
    """rows: (user_sub, created_at, token_usage) for the admin page; per-user totals are pseudonymous."""
    return totals_from_groups(groups_from_rows(rows))


def totals_from_groups(groups: list) -> dict:
    """groups: dicts with user_key (pseudonym), is_today, requests and token sums - aggregates only (no request rows)."""
    rate = usd_inr()
    users: dict[str, dict] = {}
    all_usd = today_usd = 0.0
    all_tokens = today_tokens = requests = 0
    for g in groups:
        usd = cost_usd(g)
        tok = int(g.get("total_tokens") or 0)
        n = int(g.get("requests") or 0)
        requests += n; all_usd += usd; all_tokens += tok
        if g.get("is_today"):
            today_usd += usd; today_tokens += tok
        key = g.get("user_key") or "user-unknown"
        row = users.setdefault(key, {"user": key, "requests": 0, "tokens": 0, "usd": 0.0, "tokens_today": 0})
        row["requests"] += n; row["tokens"] += tok; row["usd"] += usd
        if g.get("is_today"):
            row["tokens_today"] += tok
    inr = (lambda v: round(v * rate, 2)) if rate else (lambda v: None)
    per_user = sorted(users.values(), key=lambda r: -r["usd"])[:20]
    for r in per_user:
        r["inr"] = inr(r["usd"]); r["usd"] = round(r["usd"], 4)
    from app.core.settings import settings
    return {"requests": requests, "tokens": all_tokens, "usd": round(all_usd, 4), "inr": inr(all_usd),
            "today": {"tokens": today_tokens, "usd": round(today_usd, 4), "inr": inr(today_usd)},
            "usd_inr": rate, "daily_token_budget": settings.daily_token_budget or None,
            "prices_usd_per_1m": {"input": settings.llm_input_usd_per_1m, "output": settings.llm_output_usd_per_1m},
            "per_user": per_user, "basis": "Chat answers in the last 500 audited requests; Investment Board runs are not included."}
