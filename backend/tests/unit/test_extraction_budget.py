"""Large uploads: extraction gets a bigger output budget and a dense batch is retried as two halves."""
import json
from app.services import structured_extraction_service as sx


def test_empty_model_output_retries_halves_and_merges(monkeypatch):
    calls = []

    def fake_json(system, user, **kw):
        calls.append((user.count('[PAGE'), kw.get('max_completion_tokens')))
        if user.count('[PAGE') > 1:
            raise json.JSONDecodeError('Expecting value', '', 0)
        page = int(user.split('[PAGE ')[1].split(' ')[0])
        return {'metrics': [{'name': 'Revenue', 'page': page}], 'risks': []}

    monkeypatch.setattr(sx.llm_service, 'json', fake_json)
    out = sx.StructuredFinancialExtractor()._extract_batch([{'page': 1, 'text': 'a'}, {'page': 2, 'text': 'b'}])
    assert [m['page'] for m in out['metrics']] == [1, 2]
    assert calls == [(2, sx.EXTRACT_COMPLETION_TOKENS), (1, sx.EXTRACT_COMPLETION_TOKENS), (1, sx.EXTRACT_COMPLETION_TOKENS)]


def test_single_page_failure_still_raises(monkeypatch):
    import pytest
    monkeypatch.setattr(sx.llm_service, 'json', lambda *a, **k: (_ for _ in ()).throw(ValueError('empty')))
    with pytest.raises(ValueError):
        sx.StructuredFinancialExtractor()._extract_batch([{'page': 1, 'text': 'a'}])


def test_completion_budget_is_sent_to_the_model(monkeypatch):
    from app.services.llm_service import LLMService
    seen = {}
    svc = LLMService()
    monkeypatch.setattr(svc, 'complete', lambda s, u, **kw: seen.update(kw) or '{"metrics": []}')
    svc.json('sys', 'user', max_completion_tokens=12000)
    assert seen['max_completion_tokens'] == 12000
