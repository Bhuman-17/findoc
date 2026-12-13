"""Release 11: answer layout clean-up, comparison KPIs and price-history charts (offline)."""
from datetime import datetime, timedelta

from app.chat import cards
from app.services.chat_agent import AgentResult


def _quote(cid, name, price, as_of):
    return {"citation_id": cid, "source_type": "MCP", "title": name,
            "card": {"type": "quote", "citation_id": cid, "name": name, "symbol": name.split()[0].upper() + ".BSE",
                     "exchange": "BSE", "price": price, "display": f"{price:,.2f}", "unit": "INR", "as_of": as_of}}


def test_tidy_layout_removes_headings_sources_and_period_na():
    from app.services.orchestrator_service import tidy_layout, _plain_labels
    raw = ("Direct answer: ICICI Bank trades at about twice HDFC Bank [M1][M2].\n\n"
           "- Percent higher: +94.14% (period n/a) [C1]\n\nWhat's missing / limits:\n\n- No earnings data.\n\n"
           "Sources: [M2] [M1] [C1]")
    out = _plain_labels(raw)
    assert out.startswith("ICICI Bank trades")
    assert "Sources" not in out and "period n/a" not in out and "missing" not in out.lower()
    assert "[C1]" in out and "No earnings data." in out
    assert tidy_layout("**Key numbers**\n- A\n### Sources\n- [M1] x") == "- A"
    # Ordinary prose that merely starts with these words is kept.
    assert tidy_layout("Limits on SIP are 5%.\nSources say revenue rose.") == "Limits on SIP are 5%.\nSources say revenue rose."
    # Live run (Viacom18 / RIL report): headings with a parenthetical note and "evidence-backed".
    report = ("Direct answer (2 sentences)\n- Media revenue was ₹2,118 crore [S3].\n\n"
              "2–4 evidence-backed insights\n1. Subscriptions grew [S2].")
    assert tidy_layout(report) == "- Media revenue was ₹2,118 crore [S3].\n\n1. Subscriptions grew [S2]."
    assert tidy_layout("Direct answer (compact): Yes [M1].") == "Yes [M1]."


def test_ledger_lines_no_longer_say_period_na():
    from app.services.chat_agent import compose_prompt
    r = AgentResult()
    r.evidence.append({"metric": "ratio", "display_value": "1.94x", "source": "calc", "citation_id": "C1"})
    assert "period n/a" not in compose_prompt("q", r)


def test_comparison_card_has_gap_kpis_and_note():
    r = AgentResult()
    r.sources += [_quote("M1", "HDFC Bank", 808.70, "2026-11-10 15:59"), _quote("M2", "ICICI Bank", 1570.0, "2026-11-11 15:58"),
                  {"citation_id": "C1", "source_type": "CALCULATION", "title": "FinDoc calculator · PRICE COMPARISON"}]
    card = cards.build_cards(r)[0]
    assert card["type"] == "comparison" and len(card["rows"]) == 2
    gap = card["gap"]
    assert gap["higher"] == "ICICI Bank" and gap["lower"] == "HDFC Bank" and gap["citation_id"] == "C1"
    assert abs(gap["ratio"] - 1570 / 808.7) < 1e-3 and abs(gap["difference"] - 761.30) < 0.01
    assert abs(gap["pct"] - 94.14) < 0.01 and "÷" in gap["formula"]
    assert "different days" in card["note"]
    fu = cards.followups("Compare HDFC Bank and ICICI Bank share prices", r)
    assert fu[0].startswith("Which is cheaper on P/E") and len(fu) == 3


def test_comparison_skips_gap_for_mixed_units():
    r = AgentResult()
    a, b = _quote("M1", "Apple", 200.0, "2026-11-11"), _quote("M2", "Infosys", 1500.0, "2026-11-11")
    a["card"]["unit"] = "USD"
    r.sources += [a, b]
    assert "gap" not in cards.build_cards(r)[0]


def test_history_route_is_registered_and_budgeted():
    from pathlib import Path
    from app.core.rate_limit import bucket_for
    main = (Path(__file__).resolve().parents[2] / "app" / "main.py").read_text(encoding="utf-8")
    assert "app.include_router(market_history_router)" in main
    assert bucket_for("GET", "/api/market/history") == "chat"


def test_short_reply_to_our_question_keeps_the_topic():
    from app.services.chat_agent import with_followup_context
    hist = [{"role": "user", "content": "Which financial metric should I use: revenue, EBIT, net income or free cash flow?"},
            {"role": "assistant", "content": "It depends on the purpose. Do you want to judge growth, profitability or cash?"}]
    assert "Which financial metric" in with_followup_context("All", hist)
    assert with_followup_context("All", hist[:1] + [{"role": "assistant", "content": "Use free cash flow."}]) == "All"


def test_history_card_when_the_user_asks_for_a_chart_or_the_quote_failed():
    r = AgentResult()
    r.tool_log.append({"tool": "market_data", "query": "TMPV", "symbols": ["TMPV"], "ok": True, "items": 0})
    card = cards.build_cards(r, "What is TMPV trading at?")[0]
    assert card["type"] == "history" and card["items"][0]["symbol"] == "TMPV"
    r2 = AgentResult()
    r2.tool_log.append({"tool": "news", "query": "TMPV", "symbols": ["TMPV"], "ok": True, "items": 3})
    assert cards.build_cards(r2, "Latest news on TMPV") == []
    assert cards.build_cards(r2, "Show me the chart that explains the ups and downs of TMPV shares")[0]["type"] == "history"
    r3 = AgentResult()
    r3.sources.append(_quote("M1", "Infosys", 1500.0, "2026-11-11"))
    r3.tool_log.append({"tool": "market_data", "symbols": ["INFY"], "ok": True, "items": 1})
    assert [c["type"] for c in cards.build_cards(r3, "chart of Infosys")] == ["quote"]


def test_history_card_reads_a_ticker_from_the_tool_query():
    r = AgentResult()
    r.tool_log.append({"tool": "market_data", "query": "share price of TMPV", "symbols": [], "ok": False})
    assert cards.build_cards(r, "TMPV price")[0]["items"][0]["symbol"] == "TMPV"


def test_report_answer_orphan_labels_and_missing_heading():
    # Live run 2026-11-12 (Northwind risks): "[REPORTED]: x" lines left ": x", and
    # "What is missing / limitations (explicit)" stayed as a heading.
    from app.services.orchestrator_service import _plain_labels
    raw = ("- Lead sentence [S1].\n\n[REPORTED]: Revenue = INR 4,812.6 crore [S1].\n\n"
           "What is missing / limitations (explicit)\n\n- Only one risk is disclosed [S2].")
    out = _plain_labels(raw)
    assert "- Revenue = INR 4,812.6 crore [S1]." in out and "\n: " not in out
    assert "missing" not in out.lower() and "- Only one risk is disclosed [S2]." in out


def test_uncited_report_figures_get_their_passage_label():
    # Live eval mixed-1 2026-11-12: "Your report — Net Margin: 7.05%" carried no [S#], failing the citation check.
    from types import SimpleNamespace as NS
    from app.chat import critic
    result = NS(evidence=[{"metric": "Net Margin", "display_value": "7.05%", "raw_value": 7.047, "document_id": "doc"},
                          {"metric": "Net margin", "display_value": "16.50%", "citation_id": "P1"}],
                sources=[{"citation_id": "S1", "source_type": "DOCUMENT", "document_id": "doc", "page_number": 1, "excerpt": "Annual Report FY2025"},
                         {"citation_id": "S2", "source_type": "DOCUMENT", "document_id": "doc", "page_number": 1, "excerpt": "CONSOLIDATED INCOME STATEMENT"}])
    answer = "Summary line [P1].\n- Your report — Net Margin: 7.05% (FY2024).\n- Infosys 16.50% [P1].\n| 7.05% | table |"
    out = critic.cite_uncited_figures(answer, result).split("\n")
    assert out[1].endswith("[S1]") or out[1].endswith("[S2]")
    assert out[0] == "Summary line [P1]." and out[2] == "- Infosys 16.50% [P1]." and out[3] == "| 7.05% | table |"
