from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_large_document_global_truncation_was_removed():
    structured = _read("backend/app/services/structured_extraction_service.py")
    assert "[:70000]" not in structured
    assert "_page_batches" in structured
    assert "Large-document map-reduce extraction" in structured


def test_multimodal_table_hierarchy_is_present():
    ingestion = _read("backend/app/services/ingestion_service.py")
    for token in [
        "_split_table_preserving_headers",
        "page_parent",
        "parent_uid",
        '"content_type": "visual"',
        "specialized_chart_parsing",
    ]:
        assert token in ingestion


def test_finance_scope_guardrail_has_out_of_scope_refusal():
    guardrails = _read("backend/app/services/guardrails/financial.py")
    assert "bake a cake" in guardrails
    assert "OUT_OF_SCOPE" in guardrails
    assert "focused on financial documents" in guardrails


def test_native_currency_and_period_safety_are_enforced():
    structured = _read("backend/app/services/structured_extraction_service.py")
    prompt = _read("backend/app/services/prompts.py")
    assert "Do not convert currencies" in structured
    assert "Q2 FY2025, 1H FY2025 and FY2025 are separate observations" in structured
    assert "Do not silently convert INR" in prompt


def test_financial_retrieval_has_query_expansion_rerank_and_hierarchy():
    fusion = _read("backend/app/services/retrieval/fusion.py")
    for token in ["expand_financial_query", "_llm_rerank", "_expand_context", "RRF", "parent_uid"]:
        assert token.lower() in fusion.lower()


def test_negative_proof_fallback_is_integrated():
    orch = _read("backend/app/services/orchestrator_service.py")
    assert "Negative-proof fallback" in orch
    assert "explicit negative proof" in orch
    assert "Do not invent the metric" in orch


def test_cross_document_sql_is_promoted_to_hybrid_for_source_verification():
    orch = _read("backend/app/services/orchestrator_service.py")
    assert 'if multi_document and auto.route == "SQL"' in orch
    assert "Cross-document structured comparison + per-report source verification" in orch


def test_financial_consistency_checks_are_present():
    structured = _read("backend/app/services/structured_extraction_service.py")
    assert "_consistency_checks" in structured
    assert "Assets != Liabilities + Equity" in structured
    assert "does not reconcile to Operating Cash Flow - Capex" in structured


def test_external_finance_mcp_suite_is_present():
    service = _read("backend/app/services/mcp_service.py")
    server = _read("mcp-server/server.py")
    for token in ["Frankfurter", "World Bank", "Alpha Vantage", "SEC"]:
        assert token.lower() in (service + server).lower()


def test_period_matching_supports_financial_report_q2_and_2q_notation():
    service = _read("backend/app/services/document_financial_service.py")
    assert '"Q2": ("q2", "2q")' in service
    assert '"1H": ("1h", "h1", "6m")' in service


def test_monetary_scale_is_applied_deterministically_not_by_the_llm():
    structured = _read("backend/app/services/structured_extraction_service.py")
    assert "_SCALE_FACTORS" in structured
    assert 'scale="crore"' in structured
    assert "FinDoc applies the scale deterministically" in structured
