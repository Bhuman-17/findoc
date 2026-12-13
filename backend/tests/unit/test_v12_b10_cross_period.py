"""v1.2 fix 5 (B-10): cross-period growth comparisons answer with a period-mismatch caveat instead of refusing."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import DocumentMetric, DocumentRecord, DocumentSegment
from app.services import document_financial_service as dfs
from app.services.orchestrator_service import SQLResult, _growth_comparison_answer

LABELS = {"ril": "Reliance Industries", "tata": "Tata Consumer"}


def _g(uid, period, value):
    return {"metric": "Revenue Growth", "source_type": "CALCULATOR", "document_id": uid, "period": period,
            "raw_value": value, "display_value": f"{value:.2f}%", "unit": "%", "formula": "(2 - 1) / abs(1) * 100"}


def test_different_periods_get_a_caveated_table_not_a_refusal():
    text = _growth_comparison_answer(SQLResult("", [], [_g("ril", "Q2 FY24 to Q2 FY25", 0.81), _g("tata", "Q1 FY26 to Q1 FY27", 12.0)]), LABELS)
    assert "Select the same reporting years" not in text
    assert text.startswith("**Periods differ")
    assert "| Reliance Industries | Q2 FY24 to Q2 FY25 | 0.81% |" in text and "| Tata Consumer | Q1 FY26 to Q1 FY27 | 12.00% |" in text
    assert "had the highest" not in text and "does not show which company grew faster" in text


def test_same_period_comparison_unchanged():
    text = _growth_comparison_answer(SQLResult("", [], [_g("ril", "FY2024 to FY2025", 5.0), _g("tata", "FY2024 to FY2025", 7.0)]), LABELS)
    assert text.startswith("Revenue growth comparison (FY2024 to FY2025, derived):")
    assert "Tata Consumer had the highest revenue growth" in text and "Periods differ" not in text


def test_one_report_missing_is_named_and_the_other_still_shown():
    text = _growth_comparison_answer(SQLResult("", [], [_g("tata", "Q1 FY26 to Q1 FY27", 12.0)]), LABELS)
    assert "| Tata Consumer |" in text and "Not calculable from the stored figures" in text and "Reliance Industries" in text
    assert "highest" not in text
    assert "Missing compatible inputs: Reliance Industries, Tata Consumer" in _growth_comparison_answer(SQLResult("", [], []), LABELS)


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for m in (DocumentMetric, DocumentSegment, DocumentRecord):
        m.__table__.create(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(dfs, "SessionLocal", sessions)
    import app.finance.resolver  # noqa: F401  (resolver receives the session from dfs)
    with sessions() as s:
        s.add(DocumentRecord(document_uid="ril", filename="ril.pdf", stored_path="ril.pdf", company_name="Reliance Industries",
                             fiscal_year=2025, file_type="pdf"))
        for period, year, value in (("Q2 FY24", 2024, 2559630000000.0), ("Q2 FY25", 2025, 2580270000000.0)):
            s.add(DocumentMetric(document_uid="ril", company_name="Reliance Industries", metric_name="Total Revenue", fiscal_year=year,
                                 raw_value=value, unit="INR", source_page=1,
                                 metadata_json={"period": period, "scope": "consolidated", "source_scale": "crore"}))
        s.commit()
    return sessions


def test_quarterly_report_growth_is_calculated_same_quarter_previous_year(db):
    res = dfs.document_financial.query("What was revenue growth?", "ril")
    g = [e for e in res.evidence if e["metric"] == "Revenue Growth"]
    assert g and g[0]["source_type"] == "CALCULATOR" and g[0]["period"] == "Q2 FY24 to Q2 FY25"
    assert g[0]["display_value"] == "0.81%" and "2580270000000.0 - 2559630000000.0" in g[0]["formula"]
    assert not any("Cannot calculate revenue growth" in n for n in res.limitations)


def test_no_quarter_pair_still_says_cannot_calculate(db):
    with db() as s:
        s.query(DocumentMetric).filter(DocumentMetric.metadata_json.isnot(None)).filter(DocumentMetric.fiscal_year == 2024).delete()
        s.commit()
    res = dfs.document_financial.query("What was revenue growth?", "ril")
    assert not [e for e in res.evidence if e["metric"] == "Revenue Growth"]
    assert any("Cannot calculate revenue growth" in n for n in res.limitations)


def test_sub_period_parser():
    assert dfs._sub_period("Q2 FY25") == ("Q2", 2025) and dfs._sub_period("H1 FY2026") == ("H1", 2026)
    assert dfs._sub_period("FY2025") is None and dfs._sub_period("Q2 FY25 vs Q2 FY24") is None
