"""Financial evidence must be traceable; a non-empty list does not verify it."""
from decimal import Decimal
import pytest
from app.schemas.api import Citation,EvidenceItem
from app.services.capstone_verification import verify
from test_capstone_integration import capstone_workspace


def test_real_policy_citations_validate_but_wrong_page_excerpt_or_owner_do_not(capstone_workspace):
    from app.db.models import DocumentChunk,DocumentRecord
    from sqlalchemy import select
    with capstone_workspace() as db:
        chunk=db.scalar(select(DocumentChunk))
        citation=Citation(citation_id='S1',source_type='DOCUMENT',title=chunk.source_filename,
            document_id=chunk.document_uid,page_number=chunk.page_number,source_ref=chunk.chunk_uid,excerpt=chunk.chunk_text[:100])
        assert verify(db,'fixture-a',[citation],[],[],citations_required=True)['citation_verification']['verified']
        for changes in ({'page_number':999},{'excerpt':'Unrelated fabricated evidence'},{'document_id':'wrong-id'}):
            bad=citation.model_copy(update=changes)
            assert not verify(db,'fixture-a',[bad],[],[],citations_required=True)['citation_verification']['verified']
        document=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid==chunk.document_uid))
        document.owner_sub='fixture-b';db.flush()
        assert not verify(db,'fixture-a',[citation],[],[],citations_required=True)['citation_verification']['verified']


@pytest.mark.parametrize('display,raw,expected',[('70',70,True),('7',70,False),('70',7,False),('NaN',70,False)])
def test_numeric_evidence_must_match_displayed_source_rows(capstone_workspace,display,raw,expected):
    item=EvidenceItem(evidence_id='E1-risk_score',metric='risk_score',display_value=display,raw_value=raw,
                      unit='score / 100',source_type='SQL',source='Owned starter table')
    with capstone_workspace() as db:
        result=verify(db,'fixture-a',[],[item],[{'risk_score':Decimal('70.0')}],citations_required=False)
    assert result['numeric_verification']['verified'] is expected


def test_empty_required_sources_are_not_verified_and_trigger_handoff(capstone_workspace,monkeypatch):
    from app.services import capstone_service
    monkeypatch.setattr(capstone_service,'policy_retriever',lambda:type('Empty',(),{'retrieve':lambda *a,**kw:[]})())
    result=capstone_service.answer('Explain supplied policy scope.','fixture-a',mode='RAG')
    assert result.audit['citation_verification']['verified'] is False
    assert result.handoff['required'] and 'unverified' in result.answer


def test_evaluation_exports_require_explicit_opt_in():
    import importlib.util
    from pathlib import Path
    path=Path(__file__).resolve().parents[3]/'scripts/evaluation/privacy.py'
    spec=importlib.util.spec_from_file_location('evaluation_privacy_gate',path)
    gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
    with pytest.raises(PermissionError):gate.require_export_authorization()
    assert gate.require_export_authorization(True) is None


def test_invalid_retrieved_passage_is_withheld_from_answer_history_and_review(capstone_workspace,monkeypatch):
    from types import SimpleNamespace
    from app.services import capstone_service,conversation_service
    from app.db.models import HumanHandoff
    from sqlalchemy import select
    marker='PRIVATE_SOURCE_MARKER_MUST_NOT_ESCAPE'
    chunk=SimpleNamespace(source_filename='Untrusted.pdf',page_number=1,text=marker,
                          chunk_uid='nonexistent-chunk',document_id='capstone-policy-01')
    monkeypatch.setattr(capstone_service,'policy_retriever',lambda:SimpleNamespace(retrieve=lambda *a,**kw:[chunk]))
    result=capstone_service.answer('Explain the policy.','fixture-a',mode='RAG')
    assert not result.citations and not result.audit['citation_verification']['verified']
    assert marker not in result.model_dump_json()
    history=conversation_service.conversation_service.messages('fixture-a',result.conversation_id)
    assert marker not in str(history)
    with capstone_workspace() as db:
        handoff=db.scalar(select(HumanHandoff).where(HumanHandoff.reference_id==result.handoff['reference_id']))
        assert marker not in str(handoff.context_json)
