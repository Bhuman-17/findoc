"""P1.2: a policy document's page shows its rules (quoted, with page chips), not revenue tiles. Offline SQLite."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import DocumentChunk, DocumentRecord

PAGE1 = """Diversification Principles
• Asset Class Limit: No single asset class may exceed 40% of total portfolio value.
• Single Issuer Limit: Exposure to any single issuer must not exceed 10% of portfolio (5% for High Risk portfolios).
Daily monitoring + mandatory escalation2% of portfolio (hard cap)"""
PAGE3 = """• Score Threshold Breach: Any asset with risk_score > 70 triggers immediate risk manager notification within 2 hours.
Step 6: Final decision (Approve / Reject / Defer) recorded in investment_decisions table with full audit trail and times 2024
A sentence without any number about governance culture and values."""


@pytest.fixture()
def db(monkeypatch):
    from app.services import policy_summary, dashboard_service
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[DocumentRecord.__table__, DocumentChunk.__table__])
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(policy_summary, "SessionLocal", sessions)
    monkeypatch.setattr(dashboard_service, "SessionLocal", sessions)
    with sessions() as s:
        s.add(DocumentRecord(document_uid="capstone-policy-01", owner_sub="demo-public", filename="01_Investment_Strategy_Portfolio_Allocation_Guide.pdf",
                             stored_path="x", company_name="FinDoc educational policy", fiscal_year=2025, file_type="pdf",
                             page_count=5, chunk_count=2, vector_indexed=True, status="processed"))
        for i, (page, text) in enumerate(((1, PAGE1), (3, PAGE3))):
            s.add(DocumentChunk(chunk_uid=f"c{i}", document_uid="capstone-policy-01", chunk_text=text, company_name="FinDoc educational policy",
                                fiscal_year=2025, page_number=page, content_type="policy", source_filename="01.pdf"))
        s.commit()
    return sessions


def test_policy_dashboard_quotes_rules_with_pages(db):
    from app.services.dashboard_service import document_dashboard
    d = document_dashboard("capstone-policy-01")
    assert d["mode"] == "policy" and d["company"] == "Investment Strategy Portfolio Allocation Guide"
    groups = {g["key"]: g["items"] for g in d["policy_summary"]}
    limits = [i["text"] for i in groups["limits"]]
    assert "Single Issuer Limit: Exposure to any single issuer must not exceed 10% of portfolio (5% for High Risk portfolios)." in limits
    assert all(i["page"] == 1 for i in groups["limits"])
    assert any("within 2 hours" in i["text"] and i["page"] == 3 for i in groups["escalation"])
    assert any(i["text"].startswith("Daily monitoring + mandatory escalation 2%") for g in groups.values() for i in g)
    # No revenue tiles, no invented figures, and rules without numbers are not listed.
    assert d["kpis"] == {} and d["revenue_trend"] == [] and d["segments"] == []
    assert not any("culture" in i["text"] for g in groups.values() for i in g)


def test_every_rule_appears_once(db):
    from app.services.policy_summary import summarize
    texts = [i["text"] for g in summarize("capstone-policy-01")["policy_summary"] for i in g["items"]]
    assert len(texts) == len(set(texts))
