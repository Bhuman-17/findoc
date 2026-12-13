# Shared fixtures can be added here. External model/API calls are intentionally not used by default tests.
import os
import pytest

# Collection and subprocess fixtures must never use a developer's real cloud.
os.environ['FINDOC_CLOUD_IO_DISABLED'] = '1'
# Legacy fixtures stay provider-stable; factory tests explicitly select OpenAI.
os.environ['LLM_PROVIDER'] = 'azure'


@pytest.fixture(autouse=True)
def isolate_optional_research_provider(monkeypatch, request):
    """A developer's configured Exa key must never make default tests paid/live."""
    from app.core.settings import settings
    from app.data import research_providers as providers
    monkeypatch.setattr(settings,'exa_api_key','')
    monkeypatch.setattr(settings,'web_research_provider','tavily')
    # The manager agent plans with a live model call; default tests stay offline.
    monkeypatch.setattr(settings,'chat_agent_enabled',False)
    from app.services import langfuse_service
    monkeypatch.setattr(langfuse_service,'_PROMPT_MISSES',{})
    monkeypatch.setattr(providers,'_REQUESTS',{})
    monkeypatch.setattr(providers,'_CIRCUITS',{})
    # Offline fixtures keep operational billing records out of live usage totals.
    monkeypatch.setattr(providers,'_record',providers.offline_usage)
    # Public price data (quotes, answer charts) never reaches the network in default tests; a test that
    # needs prices supplies its own fake transport (P1.3 quote lane, 2026-11-13).
    from app.data import public_history
    monkeypatch.setattr(public_history,'_http_json',lambda url,params:(0,None))
    monkeypatch.setattr(public_history,'_QUOTE_CACHE',{})
    # The weekly chart fallback reads Yahoo through its own client (_payload), not _http_json.
    if request.module.__name__.rsplit('.',1)[-1]!='test_public_history':   # that module tests the client itself
        monkeypatch.setattr(public_history,'_payload',lambda *a,**k:{'available':False,'error_code':'offline_test'})


@pytest.fixture(autouse=True)
def isolate_policy_reference_database(monkeypatch):
    """Pure policy checks never open the developer's configured database in offline tests.
    Database integration fixtures override this factory with their isolated sessions.
    """
    from app.services import policy_rules
    def unavailable():
        raise RuntimeError("Reference policy database requires an isolated test fixture")
    monkeypatch.setattr(policy_rules, "SessionLocal", unavailable)
    policy_rules.clear_cache()
    yield
    policy_rules.clear_cache()
