"""Step 2C (offline): "How is the market today?" (says when the market is closed) and company results
from the user's own filing with pages. Synthetic data only; numbers in answers come from the inputs."""
import pytest

from app.chat import company_results, market_today


@pytest.mark.parametrize("q", ["How is the market today?", "How's the market doing?", "market update",
                               "How did the Sensex close?", "Is the stock market open?", "How are markets today"])
def test_market_questions(q):
    assert market_today.asks(q)


@pytest.mark.parametrize("q", ["Should I invest in the market today?", "Why did the market crash?", "Latest market news",
                               "What is a stock market?", "Will the market go up tomorrow?"])
def test_not_market_summaries(q):
    assert not market_today.asks(q)


def _overview(open_):
    return {"as_of": "2026-11-12T16:05", "market_open": open_, "source": "Synthetic",
            "indices": [{"label": "Nifty 50", "symbol": "^NSEI", "price": 24500.5, "change_pct": 0.42,
                         "intraday": [{"time": "09:15", "value": 24400}, {"time": "15:30", "value": 24500.5}]},
                        {"label": "India VIX", "symbol": "^INDIAVIX", "price": 13.2, "change_pct": -2.1}],
            "sectors": [{"label": "IT", "symbol": "^CNXIT", "price": 1, "change_pct": 1.3},
                        {"label": "Metal", "symbol": "^CNXMETAL", "price": 1, "change_pct": -0.8}],
            "gainers": [{"name": "Infosys", "symbol": "INFY", "price": 1, "change_pct": 2.5}],
            "losers": [{"name": "Tata Steel", "symbol": "TATASTEEL", "price": 1, "change_pct": -1.9}]}


def test_closed_market_says_so_and_reports_the_last_session():
    out = market_today.build(_overview(False))
    assert out["answer"].startswith("**The market is closed right now.**") and "9:15 am to 3:30 pm IST" in out["answer"]
    assert "Nifty 50:** 24,500.50 points, up 0.42%" in out["answer"] and "India VIX:** 13.20, down 2.10%" in out["answer"]
    assert "strongest IT (up 1.30%)" in out["answer"] and "weakest Metal (down 0.80%)" in out["answer"]
    assert "not investment advice" in out["answer"]
    card = out["cards"][0]
    assert card["type"] == "market" and not card["market_open"] and card["indices"][0]["intraday"]


def test_open_market_and_source_down():
    assert market_today.build(_overview(True))["answer"].startswith("**The market is open** (as of 16:05 IST")
    down = market_today.build({"indices": [], "market_open": True})
    assert not down["ok"] and not down["cards"] and not any(ch.isdigit() for ch in down["answer"])


QUARTERS = [{"period": "Q2 FY2024", "revenue_cr": 255996.0, "net_profit_cr": 19878.0, "ebitda_margin": 17.5,
             "pages": {"revenue": 2, "net_profit": 3, "ebitda_margin": 2}},
            {"period": "Q1 FY2025", "revenue_cr": 257823.0, "net_profit_cr": 17445.0, "pages": {"revenue": 1, "net_profit": 3}},
            {"period": "Q2 FY2025", "revenue_cr": 258027.0, "net_profit_cr": 19323.0, "ebitda_margin": 17.0,
             "pages": {"revenue": 1, "net_profit": 3, "ebitda_margin": 1}}]


def test_results_1_from_the_users_own_filing_with_pages(monkeypatch):
    from app.data import quarterly_results as qr
    seen = {}

    def fake(ids, owner):
        seen["ids"], seen["owner"] = ids, owner
        return [{"document_id": "doc-ril", "available": True, "unit": "₹ crore", "document": "Reliance Industries",
                 "quarters": QUARTERS}]
    monkeypatch.setattr(qr, "quarterly_results", fake)
    assert company_results.asks("Show Reliance quarterly results")
    owned = [("doc-ril", "Reliance Industries"), ("doc-nw", "Northwind Retail")]
    out = company_results.build("Show Reliance quarterly results", owned, "auth0|alice")
    assert seen == {"ids": ["doc-ril"], "owner": "auth0|alice"}          # only the matching, owned filing
    text = out["answer"]
    assert "Q2 FY2025 results from your filing" in text and "₹2,58,027 cr" in text and "+0.8% vs Q2 FY2024" in text
    assert "| Q1 FY2025 | ₹2,57,823 cr | ₹17,445 cr | — |" in text            # missing margin stays missing
    pages = sorted(c["page_number"] for c in out["citations"])
    assert pages == [1, 2, 3] and all(c["document_id"] == "doc-ril" and c["source_type"] == "DOCUMENT" for c in out["citations"])
    assert out["cards"][0]["type"] == "results"


def test_no_owned_filing_means_the_normal_research_route(monkeypatch):
    from app.data import quarterly_results as qr
    monkeypatch.setattr(qr, "quarterly_results", lambda ids, owner: [])
    assert company_results.build("Show Reliance quarterly results", [("d", "Reliance Industries")], "auth0|a") is None
    assert company_results.build("Show Infosys quarterly results", [("d", "Reliance Industries")], "auth0|a") is None


def test_board_1_two_sectors_bind_to_one_mixed_shortlist():
    # Live check 2026-11-12: "banks or IT" was rejected as an unknown company before the Board started.
    from app.investment.request_binding import bind_market_request
    from app.investment.schemas import MarketPreferences
    out = bind_market_request("Should I invest ₹10 lakh in banks or IT for 5 years?", MarketPreferences().model_dump())
    assert set(out["sectors"]) == {"financials", "technology"} and out["horizon_months"] == 60
    assert out["symbols"][:2] == ["HDFCBANK", "TCS"] and len(out["symbols"]) == 5


def test_board_risk_words_and_short_company_names():
    # Live check 2026-11-12: "careful investor" / "bold" ran as Balanced; "Adani Green" was dropped.
    from app.investment.request_binding import explicit_inputs, requested_risk
    assert requested_risk("₹5 lakh for 3 years, careful investor: HDFC Bank, TCS, Reliance") == "conservative"
    assert requested_risk("₹20 lakh for 10 years, bold: Suzlon, Tata Power, Adani Green") == "aggressive"
    assert requested_risk("Should I invest ₹10 lakh in banks or IT for 5 years?") is None
    assert explicit_inputs("bold: Suzlon, Tata Power, Adani Green")[0] == ["SUZLON", "TATAPOWER", "ADANIGREEN"]


def test_board_names_with_ampersand_and_tech():
    # Live check 2026-11-12: "HCL Tech" and "Mahindra & Mahindra" were silently dropped.
    from app.investment.request_binding import explicit_inputs
    assert explicit_inputs("balanced: Infosys, HCL Tech, Wipro")[0] == ["INFY", "HCLTECH", "WIPRO"]
    assert explicit_inputs("bold: Maruti Suzuki, Mahindra & Mahindra, Bajaj Auto")[0] == ["MARUTI", "M&M", "BAJAJ-AUTO"]
    assert explicit_inputs("Should I invest in tech stocks?")[0] == []
