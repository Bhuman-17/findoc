"""First-call speed: template greetings (no model) and the startup warm-up guard (offline)."""
from app.chat import warmup
from app.services import orchestrator_service as orch


def test_greetings_use_templates_without_the_model():
    for text in ("Hii", "hello", "thanks", "How are you?", "good morning"):
        assert orch._greeting_reply(text), text
    for text in ("What is a P/E ratio?", "Hii, what is HDFC Bank trading at?", "Compare TCS and Infosys"):
        assert orch._greeting_reply(text) is None, text


def test_warmup_is_off_in_default_tests_and_by_switch(monkeypatch):
    assert warmup.enabled() is False                  # tests set FINDOC_CLOUD_IO_DISABLED=1
    monkeypatch.setenv("FINDOC_CLOUD_IO_DISABLED", "0")
    monkeypatch.setenv("FINDOC_WARMUP", "0")
    assert warmup.enabled() is False
    monkeypatch.setenv("FINDOC_WARMUP", "1")
    assert warmup.enabled() is True


def test_warmup_opens_connections_without_a_completion(monkeypatch):
    from app.chat import models
    from app.core.settings import settings
    calls = []
    from types import SimpleNamespace
    from app.services.llm_service import llm_service
    monkeypatch.setattr(warmup,"_CONNECT_LAST",None)

    class Http:
        def get(self, url, timeout):
            calls.append(("GET", url))

        def post(self, *a, **k):
            raise AssertionError("warm-up must never request a completion")

    class Root:
        _client = Http()

    class Model:
        root_client = Root()
    monkeypatch.setattr(llm_service,"client",SimpleNamespace(_client=Http()))
    monkeypatch.setattr(settings, "azure_openai_endpoint", "https://example.invalid/", raising=False)
    models.set_model_factory(lambda effort=None: Model())
    try:
        out = warmup._warm_connections()
    finally:
        models.set_model_factory(None)
    assert out["connection"] is True
    assert calls == [("GET", "https://example.invalid/")], "one non-generation warm-up request only"
    assert "total_ms" in out


def test_warmup_never_raises(monkeypatch):
    from app.chat import models
    monkeypatch.setattr(models, "available", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert "total_ms" in warmup._warm_connections()
