"""Board v2 (P4-P7): deterministic wave plan, parallel fan-out with merged state, memo contract, numeric
verification, zero model calls for deterministic agents, 12 agents / 22 skills. Offline: every data source
is a fixture and the model client is absent (the writer falls back to verified fixed text)."""
import math
from datetime import date, timedelta

import pytest

from app.agents import registry
from app.investment.v2 import agents as A
from app.investment.v2 import engine, memo as M, plan as P
from app.skills import governed


def _weekly(seed: float, drift: float, n: int = 260):
    start = date(2021, 11, 19)
    out, price = [], 100.0 * seed
    for i in range(n):
        price *= 1 + drift + 0.02 * math.sin(i * (0.7 + seed / 10))
        d = start + timedelta(weeks=i)
        out.append({"date": d.isoformat(), "adjusted_close": round(price, 4)})
    return out


@pytest.fixture()
def offline(monkeypatch):
    from app.data import fundamentals_fast, market_data, public_history
    from app.services.llm_service import llm_service
    monkeypatch.setattr(llm_service, "client", None)
    calls = {"llm": 0}

    def no_model(*a, **k):
        calls["llm"] += 1
        raise AssertionError("model call in an offline test")
    monkeypatch.setattr(llm_service, "complete", no_model)
    series = {"TCS": _weekly(30, 0.0012), "INFY": _weekly(15, 0.0008), "WIPRO": _weekly(4, 0.0003)}
    # Twelve Data labels weeks by Monday, Yahoo by Friday: v2 must align them (live failure 2026-11-13).
    series["INFY"] = [{**p, "date": (date.fromisoformat(p["date"]) - timedelta(days=4)).isoformat()} for p in series["INFY"]]
    monkeypatch.setattr(market_data, "weekly_history", lambda s, y=5, src="auto": {"available": True, "symbol": s, "entity": s, "series": series[s],
                        "as_of": series[s][-1]["date"], "source": "Fixture weekly", "url": "https://example.com/" + s, "currency": "INR", "limitations": []})
    monkeypatch.setattr(public_history, "live_quote", lambda s: {"available": True, "symbol": s, "price": 100.5, "exchange": "NSE",
                        "as_of": "2026-11-13T10:00+05:30", "source": "Fixture (NSE)", "url": "https://example.com/q/" + s, "provider_symbol": s + ".NS"})
    monkeypatch.setattr(fundamentals_fast, "company", lambda s: {"symbol": s, "available": True, "source": "Fixture filings", "url": "https://example.com/f/" + s,
                        "as_of": {"annual": "2026-03-31", "pe": "2026-11-11"},
                        "revenue_history": [{"date": "2023-03-31", "value": 100.0}, {"date": "2024-03-31", "value": 110.0}, {"date": "2025-03-31", "value": 121.0}],
                        "metrics": {"revenue": 121.0, "net_income": 20.0, "net_margin_pct": 16.53, "pe": 18.2, "debt_to_equity": 0.1,
                                    "revenue_cagr_pct": None, "revenue_cagr_years": 2}})
    monkeypatch.setitem(governed.SKILLS, "news-intelligence", governed.Skill("news-intelligence", "News", "analysis", ("research",), "",
                        lambda **k: {"available": True, "items": [{"symbol": "TCS", "date": "2026-11-01", "headline": "TCS wins a large deal",
                                     "url": "https://example.com/n1", "publisher": "example.com", "excerpt": "TCS signed a deal."}], "limitations": []}))
    monkeypatch.setitem(governed.SKILLS, "macro-backdrop", governed.Skill("macro-backdrop", "Macro", "analysis", ("macro",), "",
                        lambda **k: {"available": True, "indicators": [{"label": "RBI repo rate", "value": 5.5, "available": True}],
                                     "highlights": ["RBI repo rate: 5.5%"], "sources": [], "limitations": []}))
    return calls


def request(objective="₹10 lakh for 5 years, balanced: TCS, Infosys, Wipro", symbols=("TCS", "INFY", "WIPRO"), **prefs):
    return {"objective": objective, "source_mode": "indian_market", "risk_preference": "balanced", "document_ids": [],
            "market_preferences": {"symbols": list(symbols), "horizon_months": 60, "investment_amount": 1000000, "weights": {},
                                   "report_documents": {}, "history_source": "auto", **prefs}}


def test_twelve_agents_and_twenty_one_skills_are_registered():
    assert len(registry.AGENTS) == 12 and len(governed.SKILLS) == 22
    assert {"compliance", "planning", "macro", "document_quality", "mutual_fund"} <= set(registry.DETERMINISTIC)
    assert sum(1 for s in governed.SKILLS.values() if s.kind == "calculator") == 10
    assert set(registry.CHAT_SPECIALISTS.values()) <= set(registry.BY_ID)


def test_plan_is_deterministic_and_in_waves():
    plan = P.build(request())
    assert [w["id"] for w in plan["waves"]] == ["plan", "gather", "analyse", "check", "memo"]
    assert plan["waves"][1]["agents"] == ["market", "fundamental", "research", "macro"]
    assert plan["waves"][2]["agents"] == ["risk", "portfolio", "planning"] and plan["waves"][3]["agents"] == ["compliance", "critic"]
    assert set(plan["not_needed"]) == {"mutual_fund", "document_quality"} and plan["understood"]["amount"] == 1000000
    assert P.build(request()) == plan


def test_fund_question_needs_no_stock_shortlist():
    plan = P.build(request("₹10,000 a month SIP for 10 years in Parag Parikh Flexi Cap Fund or a Nifty 50 index fund?", ("RELIANCE",)))
    u = plan["understood"]
    assert u["symbols"] == [] and u["monthly"] == 10000 and u["months"] == 120 and "mutual_fund" in plan["agents"]
    assert "market" in plan["not_needed"] and "portfolio" in plan["not_needed"]


def test_risk_words_map_to_profiles():
    assert P.risk_word("₹8 lakh, careful: ITC", "balanced") == "careful"
    assert P.risk_word("bold: Maruti", "balanced") == "bold"


def test_engine_runs_waves_in_parallel_and_merges_every_finding(offline):
    events = []
    state = engine.run("auth0|t", "run-1", request(), on_event=lambda a, s, **k: events.append((a, s)))
    f = state["findings"]
    assert {"market", "fundamental", "research", "macro", "risk", "portfolio", "planning", "compliance"} <= set(f)
    assert all(v["status"] in ("done", "limited") for v in f.values()), {k: v["status"] for k, v in f.items()}
    order = [a for a, s in events if s == "started"]
    assert order.index("risk") > max(order.index(a) for a in ("market", "fundamental", "research", "macro"))
    assert order.index("compliance") > max(order.index(a) for a in ("risk", "portfolio", "planning"))
    assert "_snapshot" not in f["market"]["data"]                       # internal data is not stored
    assert state["engine"] == "v2" and state["state_version"] == 2 and offline["llm"] == 0


def test_memo_contract(offline):
    memo = engine.run("auth0|t", "run-2", request())["memo"]
    for key in ("answer", "view_label", "mix", "kpis", "outcome_range", "scorecard", "charts", "why", "risks", "would_change",
                "news", "report_facts", "agents_used", "skills_used", "sources", "limits", "ask_next"):
        assert key in memo, key
    assert abs(sum(m["pct"] for m in memo["mix"]) - 100) < 0.5 and all(m["inr"] is not None for m in memo["mix"])
    o = memo["outcome_range"]
    assert o["bad"] < o["typical"] < o["good"] and o["not_forecast"] is True
    assert set(memo["charts"]) == {"price_rebased", "risk_return", "drawdown", "growth_bars"}
    assert set(memo["charts"]["price_rebased"]) == {"1Y", "3Y", "5Y"} and len(memo["charts"]["price_rebased"]["5Y"]) > 100
    assert any(p.get("mix") for p in memo["charts"]["risk_return"])
    assert all(p["value"] <= 0 for p in memo["charts"]["drawdown"])
    assert {"cagr", "lumpsum", "policy-compliance", "news-intelligence", "macro-backdrop"} <= set(memo["skills_used"])
    assert len(memo["agents_used"]) == 9 and memo["scorecard"][0]["cells"]["growth"]["rating"] in ("Strong", "Fair", "Weak")
    assert all(note.get("takeaway") and note.get("source") and note.get("unit") for note in memo["chart_notes"].values())
    assert memo["answer"] and "₹" in memo["answer"]                     # verified fallback text without a model


def test_deterministic_agents_make_no_model_call(offline):
    f = engine.run("auth0|t", "run-3", request())["findings"]
    for name in ("macro", "planning", "compliance"):
        assert f[name]["model_calls"] == 0


def test_numbers_in_prose_must_match_the_ledger():
    facts = "Suggested mix: TCS 35.00% = ₹3,50,000\nMix past yearly return 9.80%"
    assert M.grounded("TCS gets 35%. It returned 9.8% a year. It will hit 40% next year.", facts) == "TCS gets 35%. It returned 9.8% a year."
    assert A.grounded("Profit rose 12%.", "Profit 11%") == ""


def test_a_failing_agent_becomes_a_limit_not_a_stopped_run(offline, monkeypatch):
    def boom(ctx):
        raise RuntimeError("provider down")
    monkeypatch.setitem(A.GATHER, "research", boom)
    state = engine.run("auth0|t", "run-4", request())
    assert state["findings"]["research"]["status"] == "failed" and state["memo"]["answer"]
    assert any("research" in l for l in state["memo"]["limits"])


def test_stop_between_waves(offline):
    flag = {"n": 0}

    def stop():
        flag["n"] += 1
        return flag["n"] > 1                                        # allow wave 1, stop before wave 2
    state = engine.run("auth0|t", "run-5", request(), stop=stop)
    assert state["status"] == "cancelled" and "risk" not in state["findings"]


def test_policy_compliance_flags_sector_concentration_and_caps():
    from app.investment.v2.checks import policy_compliance
    mix = [{"symbol": "TCS", "label": "TCS", "pct": 50}, {"symbol": "INFY", "label": "Infosys", "pct": 30}, {"symbol": "CASH", "label": "Cash", "pct": 20}]
    out = policy_compliance(mix=mix, risk="balanced", sectors={"TCS": "IT", "INFY": "IT"})
    rules = {c["rule"].split(" (")[0]: c["passed"] for c in out["checks"]}
    assert rules["No single company above 45%"] is False and rules["No more than 60% of the stock money in one sector"] is False
    assert policy_compliance(mix=mix, risk="balanced", sectors={}, memo_text="Buy now, guaranteed returns")["checks"][-1]["passed"] is False


def test_week_alignment_labels_each_week_by_its_friday():
    h = A.align_weeks({"available": True, "series": [{"date": "2026-11-02", "adjusted_close": 1}, {"date": "2026-11-06", "adjusted_close": 2}]})
    assert [p["date"] for p in h["series"]] == ["2026-11-06"] and h["series"][0]["adjusted_close"] == 2


def test_memo_pdf_renders(offline):
    from app.investment.v2.pdf import render
    memo = engine.run("auth0|t", "run-6", request())["memo"]
    pdf = render(memo)
    assert pdf.startswith(b"%PDF") and len(pdf) > 3000


def test_fund_names_without_the_word_fund_and_whole_number_matching():
    from app.investment.extended import fund_names
    from app.data.mutual_funds import search
    assert fund_names("₹10,000 a month SIP for 10 years in Parag Parikh Flexi Cap or a Nifty 50 index fund?") == ["Parag Parikh Flexi Cap", "Nifty 50 Index Fund"]
    rows = [{"name": "UTI Nifty 500 Index Fund - Direct Plan - Growth", "code": "1"}, {"name": "Tata Nifty 50 Index Fund - Direct Plan - Growth", "code": "2"}]
    assert [r["code"] for r in search("Nifty 50 Index Fund", rows)] == ["2"]


def test_negated_guarantees_are_not_advice_language():
    from app.investment.v2.checks import advice_language
    assert advice_language("Returns are not guaranteed; there is no guarantee.") == []
    assert advice_language("This stock is guaranteed to double. Buy now.") == ["buy now", "guaranteed"]


def test_mutual_fund_agent_may_use_the_sip_calculator():
    assert governed.invoke("sip", agent="mutual_fund", amount=10000, rate_pct=12, years=10)["available"]
