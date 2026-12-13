from app.chat import warmup


def test_all_parts_continue_after_failure(monkeypatch):
    monkeypatch.setattr(warmup, "enabled", lambda: True)
    monkeypatch.setattr(warmup.time, "sleep", lambda seconds: None)
    calls = []
    def part(name):
        def run():
            calls.append(name)
            if name == "database":
                raise RuntimeError("private details")
        return run
    for name in ("local_models", "database", "retrieval", "markets", "warm_connections"):
        monkeypatch.setattr(warmup, "_" + name, part(name))
    result = warmup.warm_up()
    assert len(calls) == 5
    assert result["done"]
    assert result["parts"]["database"]["error"] == "RuntimeError"
    assert result["parts"]["markets"]["done"]
    assert all(p["duration_ms"] >= 0 for p in result["parts"].values())
    assert "private details" not in str(result)


def test_flag_disables(monkeypatch):
    monkeypatch.setenv("WARMUP_ON_STARTUP", "0")
    assert not warmup.enabled()
    monkeypatch.setattr(warmup, "_database", lambda: (_ for _ in ()).throw(AssertionError()))
    assert warmup.warm_up()["disabled"]


def test_testing_disables(monkeypatch):
    from app.core.settings import settings
    monkeypatch.setattr(settings, "app_env", "testing")
    assert not warmup.enabled()


def test_live_status():
    from app.main import live
    import asyncio
    assert isinstance(asyncio.run(live())["warmup"], dict)


def test_live_build_receipt_is_an_allowlisted_hash(monkeypatch):
    import asyncio
    from app import main
    sha = 'abcdef0123' * 4
    assert main._revision(sha.upper()) == sha
    assert main._revision('not-a-commit-sensitive-value') is None
    assert main._revision(None) is None
    monkeypatch.setattr(main, 'BUILD_REVISION', sha)
    value = asyncio.run(main.live())
    assert value['commit'] == sha and value['version'] == main.app.version


def test_retrieval_reuses_warmed_index_and_caps_load(monkeypatch):
    import sys
    from types import SimpleNamespace
    from contextlib import nullcontext
    from app.core.settings import settings
    from app.db import scope
    from app.services.retrieval import fusion
    monkeypatch.setattr(settings, "warmup_retrieval_max_chunks", 2)
    monkeypatch.setattr(scope, "database_scope", lambda owner: nullcontext())
    monkeypatch.setattr(fusion, "_BM25_CACHE", {})
    nodes = [SimpleNamespace(node_id=str(i), metadata={}, get_content=lambda: "financial statements") for i in range(4)]
    limits = []
    def load(self, **kwargs):
        limits.append(kwargs["limit"])
        return nodes[:kwargs["limit"]]
    monkeypatch.setattr(fusion.FusionRetriever, "_nodes", load)
    built = []
    class Index:
        @classmethod
        def from_defaults(cls, **kwargs):
            instance = cls()
            instance.nodes = kwargs["nodes"]
            built.append(instance)
            return instance
        def retrieve(self, query):
            return [self]
    monkeypatch.setitem(sys.modules, "llama_index.retrievers.bm25", SimpleNamespace(BM25Retriever=Index))
    assert warmup._retrieval() == {"shared_chunks": 2}
    assert limits == [2]
    assert len(built) == 1
    later = fusion.FusionRetriever()._bm25("later query", nodes[:2], 2)
    assert later[0] is built[0]
    assert built[0].similarity_top_k == 2
    # Changed authorized content must rebuild rather than serve stale passages.
    fusion.FusionRetriever()._bm25("changed scope", nodes[1:3], 1)
    assert len(built) == 2


def test_retrieval_skips_without_reusable_cache(monkeypatch):
    from app.services.retrieval import fusion
    monkeypatch.setattr(fusion, "_BM25_CACHE", None)
    monkeypatch.setattr(fusion.FusionRetriever, "_nodes", lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
    assert "skipped" in warmup._retrieval()


def test_warmup_delays_before_loading(monkeypatch):
    from app.core.settings import settings
    monkeypatch.setattr(warmup, "enabled", lambda: True)
    monkeypatch.setattr(settings, "warmup_delay_s", 20)
    calls = []
    monkeypatch.setattr(warmup.time, "sleep", lambda seconds: calls.append(seconds))
    for name in ("local_models", "database", "retrieval", "markets", "warm_connections"):
        monkeypatch.setattr(warmup, "_" + name, lambda: calls.append("part"))
    warmup.warm_up()
    assert calls == [20] + ["part"] * 5


def test_node_rows_limit_is_applied_in_sql(monkeypatch):
    from types import SimpleNamespace
    from app.services.retrieval import fusion
    from contextlib import contextmanager
    statements = []
    @contextmanager
    def session():
        def scalars(stmt):
            statements.append(stmt)
            return SimpleNamespace(all=lambda: [])
        yield SimpleNamespace(scalars=scalars)
    monkeypatch.setattr(fusion, "SessionLocal", session)
    assert fusion.FusionRetriever()._rows(owner_sub="demo-public", limit=2) == []
    assert statements[0]._limit_clause.value == 2


def test_front_door_forwards_document_scope(monkeypatch):
    from app.chat import graph, router
    calls = []
    monkeypatch.setattr(router, "decide", lambda *args, **kwargs: calls.append(kwargs))
    graph._plan({"message": "Calculate growth from 100 to 120", "document_ids": ["selected"], "active_document_scope": True})
    assert calls[0]["document_ids"] == ["selected"]
    assert calls[0]["active_document_scope"] is True
