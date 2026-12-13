"""v1.2 fix 3: EBITDA margin is answered for reports ingested before it was derived (no re-ingestion)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import DocumentMetric, DocumentRecord, DocumentSegment
from app.services import document_financial_service as dfs


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for m in (DocumentMetric, DocumentSegment, DocumentRecord):
        m.__table__.create(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(dfs, "SessionLocal", sessions)
    with sessions() as s:
        s.add(DocumentRecord(document_uid="banyan", filename="banyan.pdf", stored_path="banyan.pdf", company_name="Banyan",
                             fiscal_year=2025, file_type="pdf"))
        for year, rev, ebitda in ((2024, 5820.0, 790.0), (2025, 6150.0, 735.0)):
            meta = {"period": f"FY{year}", "scope": "consolidated"}
            s.add(DocumentMetric(document_uid="banyan", company_name="Banyan", metric_name="Total Revenue", fiscal_year=year,
                                 raw_value=rev, unit="INR crore", source_page=1, metadata_json=meta))
            s.add(DocumentMetric(document_uid="banyan", company_name="Banyan", metric_name="EBITDA", fiscal_year=year,
                                 raw_value=ebitda, unit="INR crore", source_page=1, metadata_json=meta))
        s.commit()
    return sessions


def test_ebitda_margin_calculated_from_stored_rows(db):
    res = dfs.document_financial.query("What was the EBITDA margin in FY2025?", "banyan")
    ev = [e for e in res.evidence if e["metric"] == "EBITDA Margin"]
    assert ev and ev[-1]["display_value"] == "11.95%" and ev[-1]["source_type"] == "CALCULATOR"
    assert "735.0 / 6150.0" in ev[-1]["formula"]


def test_generic_margins_question_includes_ebitda_margin(db):
    res = dfs.document_financial.query("Compare revenue growth and margins for FY2024 to FY2025", "banyan")
    periods = {e["period"] for e in res.evidence if e["metric"] == "EBITDA Margin"}
    assert {"FY2024", "FY2025"} <= periods


def test_reported_ebitda_margin_wins_over_calculation(db):
    with db() as s:
        s.add(DocumentMetric(document_uid="banyan", company_name="Banyan", metric_name="EBITDA Margin", fiscal_year=2025,
                             raw_value=12.0, unit="%", source_page=1, metadata_json={"period": "FY2025", "scope": "consolidated"}))
        s.commit()
    ev = [e for e in dfs.document_financial.query("EBITDA margin FY2025", "banyan").evidence if e["metric"] == "EBITDA Margin"]
    fy25 = [e for e in ev if e["period"] == "FY2025"]
    assert len(fy25) == 1 and fy25[0]["display_value"] == "12.00%" and fy25[0]["source_type"] == "SQL"


def _m(name, year, value, unit="INR crore", derived=False, scope="consolidated"):
    return DocumentMetric(document_uid="d", company_name="C", metric_name=name, fiscal_year=year, raw_value=value, unit=unit,
                          is_derived=derived, metadata_json={"period": f"FY{year}", "scope": scope})


def test_compare_derives_ebitda_margin_for_older_reports_without_persisting():
    from app.services import comparison_service as cs
    assert ("EBITDA Margin", "EBITDA Margin", "profitability") in cs.COMPARISON_METRICS
    rows = cs._with_ebitda_margin([_m("Total Revenue", 2025, 6150.0), _m("EBITDA", 2025, 735.0)])
    best = cs._best(rows, "EBITDA Margin", 2025, "FY2025")
    assert best is not None and round(best.raw_value, 2) == 11.95 and best.is_derived and best.unit == "%"
    assert best.id is None                                                     # in-memory only, never written


def test_compare_ebitda_margin_needs_same_unit_and_reported_wins():
    from app.services import comparison_service as cs
    mixed = cs._with_ebitda_margin([_m("Total Revenue", 2025, 6150.0), _m("EBITDA", 2025, 735.0, unit="USD million")])
    assert cs._best(mixed, "EBITDA Margin", 2025, "FY2025") is None             # no cross-unit arithmetic
    rows = cs._with_ebitda_margin([_m("Total Revenue", 2025, 6150.0), _m("EBITDA", 2025, 735.0), _m("EBITDA Margin", 2025, 12.0, unit="%")])
    assert [r.raw_value for r in rows if r.metric_name == "EBITDA Margin"] == [12.0]
