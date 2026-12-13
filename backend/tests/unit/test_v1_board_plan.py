"""MASTER RUN 4, 1.3: the v1 Board "Use web research" chip switches the dated web/news agent off (default on)."""
from app.investment.schemas import MarketPreferences
from app.investment.v2.plan import build

Q = "₹5 lakh for 3 years, balanced: Infosys, TCS"


def test_web_research_on_by_default():
    plan = build({"objective": Q, "market_preferences": {"symbols": ["INFY", "TCS"]}})
    assert "research" in plan["agents"] and "web" in plan["understood"]["sources"]
    assert MarketPreferences(symbols=["INFY"]).web_research is True


def test_web_research_off_skips_the_research_agent_only():
    on = build({"objective": Q, "market_preferences": {"symbols": ["INFY", "TCS"]}})
    off = build({"objective": Q, "market_preferences": {"symbols": ["INFY", "TCS"], "web_research": False}})
    assert "research" not in off["agents"] and "web" not in off["understood"]["sources"]
    assert set(on["agents"]) - set(off["agents"]) == {"research"}
