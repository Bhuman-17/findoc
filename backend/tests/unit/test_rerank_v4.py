"""MASTER RUN 4, 2.3: model reranker — bounded boost, time budget, per-session cache. The model is mocked (no paid call)."""
from __future__ import annotations

import time

import pytest

from app.core.settings import settings
from app.db.scope import PRINCIPAL
from app.services.llm_service import llm_service
from app.services.retrieval import fusion


class Node:
    def __init__(self, text, page=1):
        self.text, self.metadata = text, {"page_number": page, "content_type": "text"}

    def get_content(self):
        return self.text


def _cands():
    return [("a", Node("Company overview and history"), 0.050), ("b", Node("| Segment | Revenue |\n| Foods | 1,450 |"), 0.048),
            ("c", Node("Board of directors"), 0.047)]


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setattr(settings, "retrieval_llm_rerank", True)
    monkeypatch.setattr(settings, "azure_openai_api_key", "configured")
    monkeypatch.setattr(settings, "retrieval_rerank_timeout_s", 2.0)
    fusion._RERANK_CACHE.items.clear()
    token = PRINCIPAL.set("auth0|test")
    yield
    PRINCIPAL.reset(token)


def test_rerank_lifts_the_relevant_table_and_caches_per_session(monkeypatch):
    calls = []
    def fake(system, user):
        calls.append(user)
        return {"ranking": [{"id": "b", "relevance": 1.0}, {"id": "a", "relevance": 0.1}, {"id": "zz", "relevance": 1.0}]}
    monkeypatch.setattr(llm_service, "json", fake)
    r = fusion.FusionRetriever.__new__(fusion.FusionRetriever)
    out = r._llm_rerank("segment revenue", _cands())
    assert [u for u, _, _ in out][0] == "b" and {u for u, _, _ in out} == {"a", "b", "c"}     # unknown id 'zz' ignored
    r._llm_rerank("Segment   revenue", _cands())                                                 # same session question
    assert len(calls) == 1


def test_cache_is_per_user(monkeypatch):
    calls = []
    monkeypatch.setattr(llm_service, "json", lambda s, u: calls.append(u) or {"ranking": []})
    r = fusion.FusionRetriever.__new__(fusion.FusionRetriever)
    r._llm_rerank("segment revenue", _cands())
    PRINCIPAL.set("auth0|user")
    r._llm_rerank("segment revenue", _cands())
    assert len(calls) == 2


def test_slow_or_failing_reranker_keeps_the_hybrid_order(monkeypatch):
    monkeypatch.setattr(settings, "retrieval_rerank_timeout_s", 0.2)
    monkeypatch.setattr(llm_service, "json", lambda s, u: time.sleep(1) or {"ranking": [{"id": "c", "relevance": 1}]})
    r = fusion.FusionRetriever.__new__(fusion.FusionRetriever)
    assert [u for u, _, _ in r._llm_rerank("q", _cands())] == ["a", "b", "c"]
    def boom(s, u):
        raise RuntimeError("provider down")
    monkeypatch.setattr(llm_service, "json", boom)
    assert [u for u, _, _ in r._llm_rerank("q2", _cands())] == ["a", "b", "c"]


def test_pool_20_sends_shorter_excerpts(monkeypatch):
    seen = {}
    monkeypatch.setattr(settings, "retrieval_rerank_pool", 20)
    monkeypatch.setattr(llm_service, "json", lambda s, u: seen.setdefault("u", u) and {"ranking": []})
    cands = [(f"id{i}", Node("x" * 2000), 0.05 - i * 0.001) for i in range(22)]
    fusion.FusionRetriever.__new__(fusion.FusionRetriever)._llm_rerank("q", cands)
    assert seen["u"].count("ID=") == 20 and "x" * 701 not in seen["u"]


def test_off_by_default_until_the_slo_gate_decides():
    from app.core.settings import Settings
    assert Settings.model_fields["retrieval_llm_rerank"].default is False
    assert Settings.model_fields["retrieval_rerank_pool"].default == 14
