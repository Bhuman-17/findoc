"""MASTER RUN 2 pages: Markets today, Compare companies, Portfolio check-up (offline; no paid calls)."""
from __future__ import annotations
from tests.unit.test_capstone_integration import capstone_workspace

import time
from datetime import date, timedelta

import pytest

from app.data import nse_catalog as cat
from app.services import page_jobs
from app.services.document_names import friendly_name


# -- catalog and names ----------------------------------------------------------------------------------------------
def test_catalog_lists_the_nifty50_and_resolves_names_people_type():
    assert len(cat.NIFTY50) == 50 and len(set(cat.NIFTY50)) == 50
    cases = {"Asian Paints": "ASIANPAINT", "Berger Paints": "BERGEPAINT", "Dr. Reddy's": "DRREDDY", "Sun Pharma": "SUNPHARMA",
             "Eternal (Zomato)": "ETERNAL", "Zomato": "ETERNAL", "L&T": "LT", "HUL": "HINDUNILVR", "SBI": "SBIN",
             "Kotak Mahindra Bank": "KOTAKBANK", "Dixon Technologies": "DIXON", "gold etf": "GOLDBEES", "RELIANCE.NS": "RELIANCE"}
    for text, symbol in cases.items():
        assert (cat.resolve(text) or {}).get("symbol") == symbol, text
    assert cat.resolve("Nippon India Small Cap Fund") is None          # funds go to the AMFI lookup
    assert cat.info("GOLDBEES")["asset_type"] == "Gold" and cat.info("TITAN")["asset_type"] == "Stock"


@pytest.mark.parametrize("filename,company,year,doc_id,expected", [
    ("AR_29313_INFY_2025_2026_U_8985411_30052026200413.pdf", None, None, None, "Infosys Annual Report FY26"),
    ("01_Investment_Strategy_Portfolio_Allocation_Guide.pdf", "FinDoc educational policy", 2025, "capstone-policy-01",
     "Investment Strategy & Portfolio Allocation Guide"),
    ("x.pdf", "FinDoc educational policy", 2025, "capstone-policy-02", "Risk Management & Exposure Policy"),
    ("RIL-Media-Release-Q2-FY2024-25.pdf", None, None, None, "Reliance Industries Q2 FY25 Results"),
    ("abc123def456__TataConsumer_Q1FY26_results.pdf", "Tata Consumer Products", 2026, None, "Tata Consumer Products Q1 FY26 Results"),
    ("TCS_Q3_FY2025_Press_Release.pdf", None, None, None, "Tata Consultancy Services Q3 FY25 Results"),
])
def test_documents_get_friendly_names(filename, company, year, doc_id, expected):
    assert friendly_name(filename, company, year, doc_id) == expected
    assert "educational policy" not in friendly_name(filename, company, year, doc_id).lower()


# -- portfolio input -----------------------------------------------------------------------------------------------
from app.services.portfolio_checkup import CheckupInputError, inr, parse_file, short_fund_name, template_csv  # noqa: E402


def test_broker_exports_are_read_as_they_are():
    zerodha = b"Instrument,Qty.,Avg. cost,LTP,Cur. val,P&L,Net chg.,Day chg.\nRELIANCE,10,2400,2900,29000,5000,20.8,0.5\nGOLDBEES-EQ,100,55,60,6000,500,9,0.1\n"
    out = parse_file("holdings.csv", zerodha)
    assert out["holdings"][0] == {"name": "RELIANCE", "quantity": 10.0, "amount": 29000.0, "pct": None}
    assert out["holdings"][1]["name"] == "GOLDBEES" and out["format"] == "broker export"
    groww = b"Stock Name,ISIN,Quantity,Average buy price,Buy value,Closing price,Closing value,Unrealised P&L\nTitan Company,INE280A01028,20,3000,60000,3400,68000,8000\n"
    assert parse_file("groww.csv", groww)["holdings"][0]["amount"] == 68000.0
    upstox = b"Scrip Name,Quantity,Avg Price,LTP,Current Value\nLARSEN & TOUBRO,15,3200,3600,54000\n"
    assert parse_file("upstox.csv", upstox)["holdings"][0]["quantity"] == 15.0
    tpl = parse_file("t.csv", template_csv().encode())
    assert [h["name"] for h in tpl["holdings"]] == ["Reliance Industries", "Titan", "Nippon India Small Cap Fund"]
    with pytest.raises(CheckupInputError, match="No holdings table"):
        parse_file("x.csv", b"foo,bar\n1,2\n")


def test_money_and_fund_names_read_naturally():
    assert inr(300000) == "₹3 lakh" and inr(12500000) == "₹1.25 crore" and inr(45000) == "₹45,000"
    assert short_fund_name("Nippon India Small Cap Fund - Direct Plan - Growth Option") == "Nippon India Small Cap Fund (Direct, Growth)"


# -- shared fakes ------------------------------------------------------------------------------------------------------
def _weekly(growth: float, n: int = 270, wobble: float = 0.0):
    start = date(2021, 1, 1)
    v, out = 100.0, []
    for i in range(n):
        v *= 1 + growth + (wobble if i % 2 else -wobble)
        out.append({"date": (start + timedelta(days=7 * i)).isoformat(), "adjusted_close": round(v, 4)})
    return {"available": True, "series": out, "source": "fake"}


@pytest.fixture
def fake_market(monkeypatch):
    from app.investment.v2 import agents as v2
    from app.data import public_history, instruments, mutual_funds
    monkeypatch.setattr(v2, "yahoo_weekly", lambda s: {**_weekly(0.003 if s != "ASIANPAINT" else -0.001, wobble=0.01), "symbol": s})
    monkeypatch.setattr(public_history, "live_quote", lambda s: {"price": {"TITAN": 3400.0, "LT": 3600.0, "HINDUNILVR": 2500.0}.get(s, 100.0), "as_of": "2026-11-13"})
    daily = [{"date": (date(2021, 11, 1) + timedelta(days=i)).isoformat(), "close": 15000 * (1.0004 ** i)} for i in range(1830)]
    monkeypatch.setattr(instruments, "history", lambda s, d=31: {"available": True, "series": daily, "source": "fake"})
    monkeypatch.setattr(mutual_funds, "schemes", lambda **k: [{"code": "1", "name": "Nippon India Small Cap Fund - Direct Plan - Growth Option",
                                                                "nav": 150.0, "nav_date": "2026-11-12"},
                                                               {"code": "2", "name": "Nippon India Liquid Fund - Direct Plan - Growth Option",
                                                                "nav": 6000.0, "nav_date": "2026-11-12"}])
    monkeypatch.setattr(mutual_funds, "_history", lambda code: ([(date(2021, 1, 1) + timedelta(days=7 * i), 50 * (1.003 ** i)) for i in range(270)], {}))


def test_portfolio_checkup_scores_policy_and_history(fake_market, capstone_workspace):
    from app.services.portfolio_checkup import SAMPLE, build
    r = page_jobs.run_inline("portfolio", "me", lambda j: build(j, SAMPLE, "medium"))
    s = r["sections"]
    assert not r["errors"] and 0 <= s["summary"]["score"] <= 100
    assert abs(sum(h["weight"] for h in s["summary"]["holdings"]) - 100) < 0.01
    policy = {c["holding"]: c for c in s["policy"]["checks"]}
    assert policy["Reliance Industries"]["status"] == "red" and s["policy"]["limit_pct"] == 10.0
    assert policy["Nippon India Small Cap Fund (Direct, Growth)"]["status"] == "info"          # pooled fund
    assert s["policy"]["source"]["label"] == "Investment Strategy & Portfolio Allocation Guide p.1"
    assert {"1Y", "3Y"} <= set(s["performance"]["vs_nifty"]) and s["performance"]["risk_return"]
    assert s["critic"]["passed"] and "rebalance" in s["board_request"]["text"].lower() and "worth ₹8 lakh" in s["board_request"]["text"]
    agents = [a["id"] for a in r["agents"]]
    for a in ("portfolio", "risk", "compliance", "market", "fundamental", "critic"):
        assert a in agents
    assert not any(w in " ".join(s["to_consider"]).lower() for w in ("buy now", "sell now"))


def test_quantities_are_priced_and_high_risk_uses_the_5_percent_limit(fake_market):
    from app.services.portfolio_checkup import build
    holdings = [{"name": "Titan", "quantity": 20}, {"name": "L&T", "quantity": 15}, {"name": "Hindustan Unilever", "quantity": 30}]
    r = page_jobs.run_inline("portfolio", "me", lambda j: build(j, holdings, "high"))
    rows = {h["label"]: h for h in r["sections"]["summary"]["holdings"]}
    assert rows["Titan Company"]["amount"] == 68000.0 and rows["Larsen & Toubro"]["price"] == 3600.0
    assert r["sections"]["policy"]["limit_pct"] == 5.0


# -- compare -------------------------------------------------------------------------------------------------------------
@pytest.fixture
def fake_compare(monkeypatch):
    from app.data import fundamentals_fast, public_history
    from app.investment.v2 import news

    def company(sym):
        big = sym == "ASIANPAINT"
        return {"available": True, "url": "https://example.test", "source": "fake filings", "as_of": {"annual": "2026-03-31"},
                "metrics": {"revenue": (3.5e11 if big else 1.2e11), "revenue_growth_pct": 5.1 if big else 2.9, "revenue_cagr_pct": 8.0 if big else 9.0,
                            "operating_margin_pct": 15.8 if big else 12.6, "net_margin_pct": 12.2 if big else 9.6, "roe_pct": 20.2 if big else 16.3,
                            "debt_to_equity": 0.18 if big else 0.09, "pe": 50.3 if big else 45.6, "eps": 40.0},
                "revenue_history": [{"date": f"{y}-03-31", "value": (3e11 if big else 1e11) * (1 + 0.05 * (y - 2022))} for y in range(2022, 2027)],
                "operating_margin_history": [{"date": f"{y}-03-31", "value": 15.0 + (y - 2022) * 0.2} for y in range(2022, 2027)],
                "net_income_history": [{"date": f"{y}-03-31", "value": 4e10 + (y - 2022) * 1e9} for y in range(2022, 2027)]}
    monkeypatch.setattr(fundamentals_fast, "company", company)
    pts = [{"date": (date(2025, 11, 1) + timedelta(days=i)).isoformat(), "close": 100 + i * 0.05} for i in range(250)]
    monkeypatch.setattr(public_history, "daily_closes", lambda s, d=366: {"available": True, "series": pts, "source": "fake prices", "url": "u"})
    monkeypatch.setattr(news, "collect", lambda *a, **k: {"items": [], "limitations": []})


def test_compare_by_names_scores_face_off_and_critic(fake_compare):
    from app.services.compare_companies import build
    r = page_jobs.run_inline("compare", "me", lambda j: build(j, [{"name": "Asian Paints"}, {"name": "Berger Paints"}]))
    sc = r["sections"]["scorecard"]
    assert r["sections"]["mode"] == "compare" and len(sc["face_off"]) == 8
    winners = {row["key"]: row["winner"] for row in sc["face_off"]}
    assert winners["revenue_cr"] == "a" and winners["debt_to_equity"] == "b" and winners["pe"] == "b"
    assert sc["verdict"].startswith("Asian Paints leads on") and "not a buy or sell" in sc["verdict"]
    assert "P/E" in sc["verdict"] or "price to earnings" in sc["verdict"].lower()
    assert {x["axis"] for x in sc["radar"]} == {"growth", "profitability", "valuation", "safety", "momentum"}
    assert r["sections"]["critic"]["passed"] and r["sections"]["charts"]["revenue"]["takeaway"]
    assert {a["id"] for a in r["agents"]} >= {"fundamental", "market", "research", "critic"}


def test_same_company_twice_switches_to_what_changed(fake_compare):
    from app.services.compare_companies import build
    r = page_jobs.run_inline("compare", "me", lambda j: build(j, [{"name": "Asian Paints"}, {"name": "asian paints"}]))
    wc = r["sections"]["what_changed"]
    assert r["sections"]["mode"] == "what_changed" and wc["mode"] == "public"
    assert {t["label"] for t in wc["tiles"]} == {"Revenue", "Net profit", "Operating margin"}


def test_unknown_company_gets_a_plain_reason(fake_compare):
    from app.services.compare_companies import build
    r = page_jobs.run_inline("compare", "me", lambda j: build(j, [{"name": "Asian Paints"}, {"name": "Totally Unknown Pvt"}]))
    assert "not found as an NSE-listed company" in r["errors"]["scorecard"]


# -- markets today -------------------------------------------------------------------------------------------------------
def _chart(symbol, price, prev, currency="INR"):
    return {"chart": {"result": [{"meta": {"symbol": symbol, "currency": currency, "regularMarketPrice": price, "chartPreviousClose": prev,
                                            "regularMarketTime": 1794560000},
                                   "timestamp": [1794550000, 1794555000, 1794560000],
                                   "indicators": {"quote": [{"close": [prev, (prev + price) / 2, price]}]}}]}}


def test_ticker_converts_gold_and_chat_shows_the_same_nifty(monkeypatch):
    from app.services import markets_today as mt
    from app.data import public_history
    levels = {"^NSEI": (25144.3, 25255.4), "^BSESN": (81592.45, 81880.0), "^NSEBANK": (61034.1, 60790.0), "^INDIAVIX": (15.49, 17.56),
              "GC=F": (4000.0, 3977.3), "SI=F": (50.0, 50.05), "BZ=F": (96.75, 95.82), "INR=X": (94.22, 93.70)}

    def fake(url, params):
        sym = url.rsplit("/", 1)[-1]
        price, prev = levels[sym]
        return 200, _chart(sym, price, prev, "USD" if sym in ("GC=F", "SI=F", "BZ=F") else "INR")
    monkeypatch.setattr(mt, "_http_json", fake)
    monkeypatch.setattr(mt, "_CACHE", {})
    p = mt._prices()
    gold = next(t for t in p["ticker"] if t["key"] == "GC=F")
    assert gold["label"] == "GOLD ₹/10g" and gold["value"] == round(4000.0 * 94.22 / mt.TROY_OZ_G * 10, 0)
    assert [t["label"] for t in p["ticker"]][:4] == ["NIFTY 50", "SENSEX", "BANK NIFTY", "INDIA VIX"]
    mt._CACHE["prices"] = (time.monotonic(), p)
    from app.chat.quotes import index_level
    out = index_level("Where is Nifty 50 now?")
    assert out and out["cards"][0]["price"] == p["levels"]["^NSEI"]["price"] == 25144.3


def test_why_it_matters_falls_back_to_the_publisher_without_a_model(monkeypatch):
    from app.services import markets_today as mt
    from app.core.settings import settings
    monkeypatch.setattr(settings, "azure_openai_api_key", "")
    items = [{"headline": "Nifty falls 1% as banks slide", "excerpt": "Banks dragged the index lower. Analysts expect volatility."}]
    mt._why(items)
    assert items[0]["why_it_matters"] == "Banks dragged the index lower."


# -- jobs and routes ----------------------------------------------------------------------------------------------------
def test_jobs_belong_to_their_owner_and_can_be_stopped():
    def slow(job):
        for _ in range(50):
            job.step("market", "working…")
            time.sleep(0.02)
    first = page_jobs.start("t", "alice", slow)
    assert page_jobs.get(first["job_id"], "bob") is None and page_jobs.stop(first["job_id"], "bob") is None
    assert page_jobs.stop(first["job_id"], "alice")
    deadline = time.time() + 5
    while page_jobs.get(first["job_id"], "alice")["status"] in ("queued", "running") and time.time() < deadline:
        time.sleep(0.05)
    assert page_jobs.get(first["job_id"], "alice")["status"] == "stopped"


def test_page_routes_need_sign_in():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.get("/api/markets/today").status_code == 401
    assert c.post("/api/compare/companies", json={"a": {"name": "x"}, "b": {"name": "y"}}).status_code == 401
    assert c.post("/api/portfolio/checkup", json={"holdings": [{"name": "x", "amount": 1}]}).status_code == 401


@pytest.mark.parametrize("query,expected", [
    ("₹6 lakh for 3 years, careful: Asian Paints, Pidilite, Titan", ["ASIANPAINT", "PIDILITIND", "TITAN"]),
    ("₹20 lakh for 10 years, bold: Eternal (Zomato), Trent, Dixon Technologies", ["ETERNAL", "TRENT", "DIXON"]),
    ("Rebalance this medium-risk portfolio: Reliance Industries ₹3 lakh; Bajaj Finance ₹2 lakh; Asian Paints ₹1 lakh; "
     "State Bank of India ₹1 lakh", ["RELIANCE", "BAJFINANCE", "ASIANPAINT", "SBIN"]),
    ("Compare TCS, Infosys and Wipro", ["TCS", "INFY", "WIPRO"]),
    ("Compare Kotak Mahindra Bank and Axis Bank", ["KOTAKBANK", "AXISBANK"]),
])
def test_board_keeps_every_named_company_in_order(query, expected):
    """Live 13 Nov: 'careful: Asian Paints, Pidilite, Titan' ran on Asian Paints alone (short names are not the
    exchange's legal names); 'State Bank of India' must not add Bank of India; 'Kotak Mahindra' is not M&M."""
    from app.investment.universe import discover
    assert discover(query)["symbols"] == expected


def test_ordinary_words_do_not_select_stocks():
    assert cat.find_in_text("I want to be a hero investor with a titan of a portfolio") == []


@pytest.mark.parametrize("query,expected", [
    ("₹6 lakh for 3 years, careful: Asian Paints, Pidilite, Titan", ["ASIANPAINT", "PIDILITIND", "TITAN"]),
    ("₹20 lakh for 10 years, bold: Eternal (Zomato), Trent, Dixon Technologies", ["ETERNAL", "TRENT", "DIXON"]),
    ("Rebalance this medium-risk portfolio: Reliance Industries ₹3 lakh; Bajaj Finance ₹2 lakh; Asian Paints ₹1 lakh; "
     "State Bank of India ₹1 lakh; Nippon India Small Cap Fund ₹1 lakh. I want to add ₹2 lakh more.",
     ["RELIANCE", "BAJFINANCE", "ASIANPAINT", "SBIN"]),
    ("Compare Mahindra & Mahindra and Maruti", ["M&M", "MARUTI"]),
])
def test_board_request_binding_keeps_every_named_company(query, expected):
    """The Board's intent step (request_binding) is a second lookup; live 13 Nov it still dropped Pidilite."""
    from app.investment.request_binding import explicit_inputs
    assert explicit_inputs(query)[0] == expected


def test_fund_only_clarification_does_not_block_a_rebalance(monkeypatch, capstone_workspace):
    """Live 13 Nov: the Portfolio hand-off stopped on the model's "Nippon India Small Cap Fund is not in the universe"."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.investment import agents, routes
    from app.investment.schemas import IntentResult, MarketPreferences
    from app.services.auth_service import CurrentUser, get_current_user
    # Intent always authorizes the requested documents, even for an empty
    # selection. Keep that boundary on this test's isolated database.
    monkeypatch.setattr(routes, 'SessionLocal', capstone_workspace)
    prefs = MarketPreferences(symbols=["RELIANCE", "SBIN"])
    monkeypatch.setattr(agents, "classify", lambda *a, **k: IntentResult(investment=True, confidence=0.9, source_mode="indian_market",
        market_preferences=prefs, clarification="The fund Nippon India Small Cap Fund is not in the universe; confirm."))
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(sub="auth0|t", username="t", email="t@x", role="Analyst", roles=("Analyst",))
    try:
        c = TestClient(app)
        q = "Rebalance my medium-risk portfolio worth ₹5 lakh across Reliance Industries, State Bank of India and Nippon India Small Cap Fund."
        assert c.post("/api/board/intent", json={"query": q, "document_ids": [], "scope_mode": "AUTO"}).json()["clarification"] == ""
        q2 = "Rebalance my portfolio across Reliance Industries and State Bank of India."      # no fund named: keep it
        assert c.post("/api/board/intent", json={"query": q2, "document_ids": [], "scope_mode": "AUTO"}).json()["clarification"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_lowercase_ticker_takes_the_fast_price_path(monkeypatch):
    """Golden X02: "infy share price?" went to the research agent (16.6 s) because "infy" was not a known name."""
    from app.chat import quotes
    from app.data import public_history, securities
    monkeypatch.setattr(securities, "quote_query", lambda q: (q, {"quote_symbol": "INFY.NS", "name": "Infosys"}))
    monkeypatch.setattr(public_history, "live_quote", lambda s: {"available": True, "price": 1141.5, "previous_close": 1151.2, "entity": "Infosys",
                                                                "exchange": "NSE", "symbol": "INFY", "provider_symbol": "INFY.NS",
                                                                "as_of": "2026-11-13T15:30:00", "source": "fake", "url": "https://example.test"})
    out = quotes.stock_quote("infy share price?")
    assert out and "Infosys" in out["answer"] and "₹1,141.50" in out["answer"]
    assert quotes.stock_quote("What is Tata trading at?") is None          # a group name is never guessed


def test_gold_in_india_is_answered_in_rupees_per_10_grams(monkeypatch):
    """Golden M08: "gold price in India today per 10 grams" was answered in US$ per troy ounce."""
    from app.chat import quotes
    from app.services import markets_today as mt
    monkeypatch.setattr(mt, "metal_inr", lambda s: {"key": s, "value": 117802.0, "change_pct": 0.65, "usd_per_oz": 3888.4, "usd_inr": 94.23,
                                                    "formula": "COMEX USD/oz × USD/INR ÷ 31.1034768 × 10", "as_of": "2026-11-13T15:30+05:30"})
    out = quotes.index_level("What is the gold price in India today per 10 grams?")
    assert out and "₹117,802 per 10 grams" in out["answer"] and "GST" in out["answer"]
    assert out["cards"][0]["unit"] == "INR per 10 grams"


def test_one_click_examples(monkeypatch):
    """MASTER RUN 3 task 3: Markets today offers exactly the three examples; the three sample portfolios resolve."""
    from app.services import markets_today as mt
    from app.services.portfolio_checkup import SAMPLES
    monkeypatch.setattr(mt, "_part", lambda part, wait: (None, None))
    assert mt.today(wait=False)["chips"] == ["Why did Nifty move today?", "What is driving gold prices?", "Which sector did best this week?"]
    assert [v["label"] for v in SAMPLES.values()] == ["Beginner: 3 large caps", "IT-heavy", "Balanced: stocks + funds + gold ETF"]
    assert all(cat.resolve(h["name"]) for v in SAMPLES.values() for h in v["holdings"] if "Fund" not in h["name"])


def test_fundamentals_and_portfolio_review_lanes_offline(monkeypatch):
    """Golden C02 (annual figures + comparison card, fast) and P01 (10% limit + human review), without network."""
    from app.chat import fundamentals_compare as fc, portfolio_review_lane as pr
    from app.services import compare_companies as cc
    prof = lambda name: {"available": True, "fundamentals_ok": True, "name": name, "as_of": "2026-03-31", "source": "fake", "source_url": "u",
                         "metrics": {"revenue_growth_pct": 4.6 if name == "INFY" else 4.0, "operating_margin_pct": 20.3 if name == "INFY" else 16.1}}
    monkeypatch.setattr(cc, "profile_from_name", prof)
    out = fc.build("Compare Infosys and Wipro on revenue growth and operating margin for the latest fiscal year")
    assert out["cards"][0]["variant"] == "fundamentals" and [m["label"] for m in out["cards"][0]["metrics"]] == ["Revenue growth", "Operating margin"]
    assert "FY2026" in out["answer"] and len(out["citations"]) == 2
    assert not fc.asks("Compare Kotak Mahindra Bank and Axis Bank share prices")
    monkeypatch.setattr(pr, "_policy_citation", lambda: {"citation_id": "S1", "source_type": "DOCUMENT", "title": "01.pdf", "excerpt": "10%"})
    r = pr.build("Review my portfolio: 40% Reliance, 25% HDFC Bank, 20% Infosys, 15% cash. Is it too concentrated?")
    assert r["handoff"]["required"] and "Reliance Industries 40%" in r["answer"] and "10% single-issuer limit" in r["answer"]
    assert pr.build("My target is 60% equity / 40% debt but I'm now at 68/32. Do I need to rebalance and how?") is None


def test_inference_reads_as_interpretation():
    from app.services.orchestrator_service import _plain_labels
    assert "nference" not in _plain_labels("This is an inference. INFERENCE: x")
