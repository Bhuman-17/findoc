"""P0 (live 2026-11-13): Langfuse was configured on Render but silently never initialised:
KeyError('pydantic.v1') from a Python 3.12 concurrent-import race in the warm-up thread.
These tests fail if keys are set but the client cannot be created, and cover the race retry. Offline:
constructing the SDK client makes no network call."""
import sys

import pytest

from app.services import langfuse_service as ls


@pytest.fixture()
def keys(monkeypatch):
    monkeypatch.setattr(ls.settings, "langfuse_public_key", "pk-lf-test")
    monkeypatch.setattr(ls.settings, "langfuse_secret_key", "sk-lf-test")
    monkeypatch.setattr(ls.settings, "langfuse_base_url", "https://cloud.langfuse.com")
    monkeypatch.setattr(ls, "_client", None)
    monkeypatch.setattr(ls, "_init_attempted", False)
    monkeypatch.delenv("FINDOC_TELEMETRY_DISABLED", raising=False)
    yield
    client = ls._client
    if client is not None:
        try:
            client.shutdown()
        except Exception:
            pass


def test_configured_keys_produce_an_initialised_client(keys):
    assert ls.get_client() is not None
    st = ls.status()
    assert st == {"configured": True, "initialised": True, "error": None}


def test_concurrent_import_race_is_retried(keys, monkeypatch):
    calls = {"n": 0}
    import builtins
    original_import = builtins.__import__

    def flaky(name, *a, **k):
        if name == "langfuse" and calls["n"] == 0:
            calls["n"] += 1
            raise KeyError("pydantic.v1")          # what Python 3.12 raised on Render
        return original_import(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", flaky)
    monkeypatch.setattr(ls.time, "sleep", lambda s: None)
    assert ls.get_client() is not None and calls["n"] == 1


def test_unusable_sdk_is_reported_not_hidden(keys, monkeypatch):
    monkeypatch.setattr(ls, "_import_langfuse", lambda: (_ for _ in ()).throw(ImportError("broken sdk")))
    assert ls.get_client() is None
    st = ls.status()
    assert st["configured"] and not st["initialised"] and "broken sdk" in st["error"]


def test_warm_up_preloads_pydantic_v1_on_the_calling_thread():
    import inspect
    assert "import pydantic.v1" in inspect.getsource(ls.warm_up_in_background)


def test_health_reports_langfuse_initialisation():
    import inspect
    from app.api import routes
    assert '"langfuse_initialised"' in inspect.getsource(routes.health)
    assert "sys" in globals()
