"""Unlisted issuer: the reply quotes the user's own parent report verbatim with its page; nothing otherwise."""
from types import SimpleNamespace

from app.services import orchestrator_service as orch

ISSUER = {'name': 'Jio Platforms', 'aliases': ('jio platforms', 'reliance jio'), 'parent': 'Reliance Industries'}


def _records(owner, company):
    return [SimpleNamespace(document_uid='R1', owner_sub=owner, company_name=company, filename='release.pdf')]


def test_quotes_owned_parent_report_with_page(monkeypatch):
    chunk = SimpleNamespace(text='Media Release\nRECORD QUARTERLY PROFIT AFTER TAX OF JIO PLATFORMS AT Rs 6,536 CRORE\nOther line.',
                            source_filename='release.pdf', page_number=1, chunk_uid='c1', document_id='R1')
    monkeypatch.setattr(orch, '_latest_document_records', lambda *a, **k: _records('alice', 'Reliance Industries Limited'))
    monkeypatch.setattr(orch.rag_service, 'evidence', lambda *a, **k: {'_raw': [chunk]})
    quote, cite, label = orch._parent_document_evidence(ISSUER, 'alice')
    assert 'JIO PLATFORMS' in quote and '6,536' in quote
    assert cite['page_number'] == 1 and cite['document_id'] == 'R1' and label == 'Reliance Industries Limited'


def test_no_owned_document_naming_the_issuer_gives_nothing(monkeypatch):
    called = []
    other = SimpleNamespace(text='Tata Sampann grew 58%', source_filename='tata.pdf', page_number=2, chunk_uid='t', document_id='R1')
    monkeypatch.setattr(orch.rag_service, 'evidence', lambda *a, **k: called.append(1) or {'_raw': [other]})
    monkeypatch.setattr(orch, '_latest_document_records', lambda *a, **k: _records('alice', 'Tata Consumer Products Limited'))
    assert orch._parent_document_evidence(ISSUER, 'alice') is None
    # Another owner's (or the public demo's) report is never used, and nothing is retrieved for it.
    called.clear()
    monkeypatch.setattr(orch, '_latest_document_records', lambda *a, **k: _records('demo-public', 'Reliance Industries Limited'))
    assert orch._parent_document_evidence(ISSUER, 'alice') is None
    assert not called


def test_owned_document_naming_the_issuer_is_used_when_no_parent_label(monkeypatch):
    chunk = SimpleNamespace(text='RECORD QUARTERLY PROFIT AFTER TAX OF JIO PLATFORMS AT Rs 6,536 CRORE',
                            source_filename='RIL-Media-Release.pdf', page_number=1, chunk_uid='c1', document_id='R1')
    monkeypatch.setattr(orch, '_latest_document_records', lambda *a, **k: _records('alice', 'RIL Media Release Q2'))
    monkeypatch.setattr(orch.rag_service, 'evidence', lambda *a, **k: {'_raw': [chunk]})
    quote, cite, label = orch._parent_document_evidence(ISSUER, 'alice')
    assert '6,536' in quote and cite['page_number'] == 1 and label == 'RIL-Media-Release.pdf'
