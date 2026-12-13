"""Source resolution follows policy text, including moved and missing rules."""
import pytest
from sqlalchemy import select, delete
from app.db.models import DocumentChunk
from app.services import policy_rules
from tests.unit.test_capstone_integration import capstone_workspace

@pytest.mark.parametrize("rule,doc,page", [
    ("single_issuer","01",1), ("sector","01",1), ("asset_class","01",1),
    ("alternatives","01",1), ("cash_buffer","02",2), ("risk_tier","07",2),
    ("escalation","07",3), ("concentration_breach","07",3)])
def test_reference_pack_sources(capstone_workspace, rule, doc, page):
    source = policy_rules.reference(rule)
    assert source is not None
    assert (source.document_id, source.page_number) == ("capstone-policy-"+doc, page)

def test_score_page():
    score, statement, values = policy_rules.score_page(
        "Single Issuer Limit: must not exceed 10% (5% for High Risk)", "single_issuer", (10,5))
    assert score > 5 and values == (5.0,10.0)
    assert statement.startswith("Single Issuer Limit:")
    assert policy_rules.score_page("single issuer discussion", "single_issuer")[0] == 0
    assert policy_rules.score_page("Tier 1 capital: minimum 8%", "risk_tier")[0] == 0

def test_moved_rule(capstone_workspace):
    from app.services.capstone_service import answer
    with capstone_workspace() as db:
        def page(n):
            return db.scalar(select(DocumentChunk).where(
                DocumentChunk.document_uid=="capstone-policy-01", DocumentChunk.page_number==n))
        first, target = page(1), page(4)
        lines = first.chunk_text.splitlines()
        moved = [line for line in lines if "Single Issuer Limit:" in line]
        assert moved
        first.chunk_text = "\n".join(line for line in lines if line not in moved)
        target.chunk_text += "\n"+"\n".join(moved)
        db.commit()
    policy_rules.clear_cache()
    assert policy_rules.reference("single_issuer").page_number == 4
    result = answer("Are my holdings compliant with investment policy?", "fixture-a", mode="HYBRID")
    assert any(c.document_id=="capstone-policy-01" and c.page_number==4 for c in result.citations)
    assert result.audit["compliance_checks"]
    assert all(c["source_page"]==4 for c in result.audit["compliance_checks"])

def test_fallback(capstone_workspace, monkeypatch):
    from app.services import capstone_service
    from types import SimpleNamespace
    with capstone_workspace() as db:
        chunks = db.scalars(select(DocumentChunk)).all()
        for c in chunks:
            c.chunk_text = "General educational context; applicability needs human review."
        db.commit()
        c = chunks[0]
        fallback = SimpleNamespace(document_id=c.document_uid, page_number=c.page_number,
            source_filename=c.source_filename, chunk_uid=c.chunk_uid, text=c.chunk_text)
    policy_rules.clear_cache()
    calls = []
    class Retriever:
        def retrieve(self, query, **kwargs):
            calls.append((query,kwargs))
            return [fallback]
    monkeypatch.setattr(capstone_service, "policy_retriever", lambda: Retriever())
    result = capstone_service.answer("Are my holdings compliant with investment policy?", "fixture-a", mode="HYBRID")
    assert result.citations and result.handoff["required"]
    assert any("governing statement unavailable" in s for s in result.audit["limitations"])
    assert any(q==policy_rules.QUERIES["single_issuer"] and kw["top_k"]==1 for q,kw in calls)

def test_no_chunks(capstone_workspace):
    from app.services import capstone_service
    with capstone_workspace() as db:
        db.execute(delete(DocumentChunk))
        db.commit()
    policy_rules.clear_cache()
    result = capstone_service.answer("Are my holdings compliant with investment policy?", "fixture-a", mode="HYBRID")
    assert result.handoff["required"]
    assert result.audit["compliance_checks"] == []
    assert result.audit["risk_classification"] == []
    assert any("Required policy rule page missing" in s for s in result.audit["limitations"])

def test_lane_omits_missing_policy_page(monkeypatch):
    from app.chat import portfolio_review_lane
    monkeypatch.setattr(policy_rules, "reference", lambda rule: None)
    result = portfolio_review_lane.build(
        "Review my portfolio: 40% Reliance, 25% HDFC Bank, 20% Infosys, 15% cash. Is it too concentrated?")
    assert result["citations"] == []
    assert result["handoff"]["required"]
    assert "p.None" not in result["answer"] and "pNone" not in result["answer"]
    assert "p.None" not in result["handoff"]["reason"]

def test_reference_miss_is_invalidated_by_ingestion(capstone_workspace):
    from app.data.capstone import ingest_policies
    policy_rules._RANKED_CACHE["single_issuer"] = (float("inf"), [])
    assert policy_rules.reference("single_issuer") is None
    ingest_policies()
    assert policy_rules.reference("single_issuer") is not None
