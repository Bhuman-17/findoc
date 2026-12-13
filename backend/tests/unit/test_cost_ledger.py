"""Step 6 cost ledger (offline): token cost, pseudonymous per-user totals, daily budget."""
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

from app.services import cost_ledger as cl


def test_cost_uses_configured_prices(monkeypatch):
    from app.core.settings import settings
    monkeypatch.setattr(settings, "llm_input_usd_per_1m", 0.25)
    monkeypatch.setattr(settings, "llm_output_usd_per_1m", 2.0)
    assert cl.cost_usd({"input_tokens": 4_000_000, "output_tokens": 1_000_000}) == pytest.approx(3.0)
    assert cl.cost_usd(None) == 0


def test_totals_are_pseudonymous_and_convert_to_rupees(monkeypatch):
    from app.core.settings import settings
    monkeypatch.setattr(settings, "usd_inr_rate", 90.0)
    now = datetime.now(timezone.utc)
    rows = [("auth0|alice", now, {"input_tokens": 1_000_000, "output_tokens": 0, "total_tokens": 1_000_000}),
            ("auth0|bob", now, {"input_tokens": 0, "output_tokens": 1_000_000, "total_tokens": 1_000_000})]
    t = cl.totals(rows)
    assert t["inr"] == pytest.approx((0.75 + 4.50) * 90) and t["today"]["tokens"] == 2_000_000
    assert [r["user"] for r in t["per_user"]] == [cl.pseudonym("auth0|bob"), cl.pseudonym("auth0|alice")]
    assert "auth0|" not in str(t)                                   # no raw identities, no question text


def test_daily_budget_blocks_with_a_friendly_message(monkeypatch):
    from app.core.settings import settings
    from app.api import routes
    from app.services.auth_service import CurrentUser
    monkeypatch.setattr(settings, "daily_token_budget", 1000)
    monkeypatch.setattr(cl, "tokens_today", lambda sub: 1500)
    with pytest.raises(HTTPException) as exc:
        routes._enforce_daily_budget(CurrentUser(sub="auth0|alice", username="a", email=None, role="Analyst"))
    assert exc.value.status_code == 429 and "allowance" in exc.value.detail
    monkeypatch.setattr(cl, "tokens_today", lambda sub: 10)
    routes._enforce_daily_budget(CurrentUser(sub="auth0|alice", username="a", email=None, role="Analyst"))   # under budget: no error
    monkeypatch.setattr(settings, "daily_token_budget", 0)
    assert not cl.over_budget("auth0|alice")                                                  # off by default


def test_group_totals_equal_row_totals_and_sql_is_aggregates_only(monkeypatch):
    """MASTER RUN 3: the admin page's cross-user figures come from findoc_admin_usage() groups, not request rows."""
    from pathlib import Path
    from app.core.settings import settings
    monkeypatch.setattr(settings, "usd_inr_rate", 90.0)
    now = datetime.now(timezone.utc)
    old = datetime(2020, 1, 1, tzinfo=timezone.utc)
    rows = [("auth0|alice", now, {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200}),
            ("auth0|alice", old, {"input_tokens": 500, "output_tokens": 100, "total_tokens": 600}),
            ("auth0|bob", now, {"input_tokens": 300, "output_tokens": 50, "total_tokens": 350})]
    merged = {}
    for g in cl.groups_from_rows(rows):                              # what the SQL returns: one row per user/day
        k = (g["user_key"], g["is_today"])
        m = merged.setdefault(k, {"user_key": k[0], "is_today": k[1], "requests": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0})
        for f in ("requests", "input_tokens", "output_tokens", "total_tokens"):
            m[f] += g[f]
    assert cl.totals_from_groups(list(merged.values())) == cl.totals(rows)
    sql = (Path(__file__).resolve().parents[3] / "docs" / "sql" / "neon_admin_totals.sql").read_text(encoding="utf-8")
    body = sql.split("DROP FUNCTION IF EXISTS public.findoc_admin_audit", 1)[1]
    assert "user_sub varchar" not in body and "GROUP BY" in body and "percentile_disc" in body
    assert "query" not in body.replace("RETURN QUERY", "").lower().replace("query_audit", "")   # no question text
