from app.services.router_service import query_router


def test_sql_route_for_exact_metric():
    assert query_router.route("What was total revenue in 2024?").route == "SQL"


def test_rag_route_for_risk_narrative():
    assert query_router.route("Explain the key cybersecurity risks in the annual report.").route == "RAG"


def test_hybrid_route_for_metric_explanation():
    assert query_router.route("Why did profitability improve in 2024?").route == "HYBRID"


def test_mcp_route_for_current_fx():
    assert query_router.route("What is the latest USD/INR exchange rate?").route == "MCP"


def test_handoff_route_for_explicit_review():
    assert query_router.route("Please escalate this to a human expert review.").route == "HANDOFF"


def test_chat_route_for_greeting():
    assert query_router.route("Hi").route == "CHAT"
    assert query_router.route("Thank you").route == "CHAT"


def test_debt_maturity_uses_hybrid_evidence():
    assert query_router.route("How much debt matures in 2026, 2027 and 2028?").route == "HYBRID"


def test_cross_company_strength_with_reason_uses_hybrid():
    assert query_router.route("Which company is financially stronger and why?").route == "HYBRID"


def test_latest_metric_in_report_does_not_escape_to_live_mcp():
    assert query_router.route("What is the latest revenue in this annual report?").route == "SQL"


def test_live_share_price_routes_to_external_finance_tool():
    assert query_router.route("What is the current market share price for MSFT?").route == "MCP"


def test_cause_and_effect_metric_question_reads_the_report_text():
    # Live run: SQL-only answered "15 matching rows" for an explanatory question.
    assert query_router.route("How did IPL media rights affect Viacom18 revenue?").route == "HYBRID"
    assert query_router.route("What was the impact of input costs on margin?").route == "HYBRID"
    assert query_router.route("What was total revenue in 2024?").route == "SQL"
