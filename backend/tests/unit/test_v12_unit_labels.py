"""v1.2 fix 4: crore/lakh report figures read '₹ crore' / '₹ lakh', never '(INR)'."""
from app.finance.units import inr_scale, with_unit
from app.services.orchestrator_service import SQLResult, _sql_answer


def test_saved_negative_edge_answer_now_reads_rupee_crore():
    # the stored shape behind "FY2025 Total Revenue = 8,420 (INR)" in the v1.1 negative-edge run
    ev = [{"metric": "Total Revenue", "display_value": "7,310", "unit": "INR", "raw_value": 73100000000.0, "period": "FY2024"},
          {"metric": "Total Revenue", "display_value": "8,420", "unit": "INR", "raw_value": 84200000000.0, "period": "FY2025"}]
    text = _sql_answer(SQLResult("SELECT 1", [], ev))
    assert "8,420 (₹ crore)" in text and "7,310 (₹ crore)" in text and "(INR)" not in text


def test_scale_sources_unit_text_metadata_and_value_ratio():
    assert inr_scale("INR crore") == "crore" and inr_scale("₹ lakh") == "lakh"
    assert inr_scale("INR", "1,240", scale="lakh") == "lakh"
    assert inr_scale("INR", "258,027", 2580270000000.0) == "crore"        # RIL gross revenue p.1
    assert inr_scale("INR", "4,512", 451200000.0) == "lakh"


def test_no_evidence_no_guess_and_other_currencies_unchanged():
    assert with_unit("195.1", "INR", 195.1) == "₹195.1"                    # per-unit rupees (ARPU) stay rupees
    assert with_unit("₹8,420.00 Cr", "INR", 84200000000.0) == "₹8,420.00 Cr"   # already labelled
    assert with_unit("1,250", "USD million", 1.25e9) == "1,250 (USD million)"
    assert with_unit("17.0%", "%") == "17.0%"


def test_composer_evidence_ledger_carries_the_rupee_scale():
    from app.services.chat_agent import AgentResult, compose_prompt
    ev = [{"metric": "Total Revenue", "display_value": "8,420", "unit": "INR", "raw_value": 84200000000.0, "period": "FY2025",
           "source": "Extracted financial metrics · page 1"}]
    assert "Total Revenue = 8,420 (₹ crore) (FY2025)" in compose_prompt("What was revenue?", AgentResult(evidence=ev))
