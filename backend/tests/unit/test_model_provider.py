"""Selected-provider integration contracts; every network path is mocked or disabled."""
from types import SimpleNamespace
import json
import pytest
from app.core.settings import settings, Settings
from app.core import model_provider as provider


@pytest.fixture
def direct(monkeypatch):
    for key,value in {"llm_provider":"openai","openai_api_key":"fixture-only","openai_llm_model":"gpt-5.4-mini",
        "openai_embedding_model":"text-embedding-3-small","azure_openai_api_key":"","azure_openai_endpoint":"",
        "azure_openai_api_version":"","azure_openai_llm_deployment":"","azure_openai_embedding_deployment":""}.items():
        monkeypatch.setattr(settings,key,value)
    return settings


def test_openai_settings_boot_without_azure(monkeypatch):
    for name in ("LLM_PROVIDER","OPENAI_API_KEY"):
        monkeypatch.delenv(name,raising=False)
    value=Settings(_env_file=None,llm_provider="openai",openai_api_key="fixture-only")
    assert value.model_configured and value.llm_model=="gpt-5.4-mini"
    assert value.embedding_model=="text-embedding-3-small" and value.embed_dim==1536
    assert "fixture-only" not in repr(value)


def test_every_client_uses_direct_provider_without_azure(direct):
    from langchain_openai import ChatOpenAI, OpenAIEmbeddings
    from llama_index.embeddings.openai import OpenAIEmbedding
    from llama_index.llms.openai import OpenAI
    sync=provider.sdk_client();asynchronous=provider.sdk_client(asynchronous=True)
    assert type(sync).__name__=="OpenAI" and type(asynchronous).__name__=="AsyncOpenAI"
    assert str(sync.base_url)=="https://api.openai.com/v1/" and sync.max_retries==0
    chat=provider.langchain_chat("minimal")
    assert isinstance(chat,ChatOpenAI) and chat.model_name=="gpt-5.4-mini" and chat.reasoning_effort=="low"
    embed=provider.langchain_embeddings()
    assert isinstance(embed,OpenAIEmbeddings) and embed.model=="text-embedding-3-small" and embed.dimensions==1536
    assert isinstance(provider.llama_embeddings(),OpenAIEmbedding)
    assert isinstance(provider.llama_chat(),OpenAI)
    sync.close()


def test_existing_vector_dimension_cannot_silently_change(direct,monkeypatch):
    monkeypatch.setattr(settings,"embed_dim",3072)
    with pytest.raises(ValueError,match="1536"):provider.llama_embeddings()


def test_model_answer_cache_is_provider_scoped_without_changing_market_cache(direct,monkeypatch):
    from app.services import cache_service as cache
    first=cache.identity_key("answer",{"question":"fixture"})
    market=cache.identity_key("market-data",{"symbol":"fixture"})
    monkeypatch.setattr(settings,"llm_provider","azure")
    assert first!=cache.identity_key("answer",{"question":"fixture"})
    assert market==cache.identity_key("market-data",{"symbol":"fixture"})


@pytest.mark.parametrize("status",[401,403,404,429,500,503])
def test_provider_status_is_not_an_evidence_denial(status,caplog):
    from app.services.provider_health import unavailable,MESSAGE
    class FixtureError(Exception):pass
    error=FixtureError("fixture-private-body");error.status_code=status
    result=unavailable(error,"fixture")
    assert result is not None and str(result)==MESSAGE
    assert "fixture-private-body" not in caplog.text and "FixtureError" in caplog.text


def test_health_is_off_in_local_dev_and_cached_for_five_minutes(direct,monkeypatch):
    from app.services import model_probe
    from app.services.llm_service import llm_service
    monkeypatch.setattr(settings,"health_llm_probe_enabled",True)
    monkeypatch.setattr(settings,"app_env","development")
    assert model_probe.probe()["state"]=="probe_disabled"
    monkeypatch.setenv("FINDOC_CLOUD_IO_DISABLED","0")
    monkeypatch.setattr(settings,"app_env","production")
    monkeypatch.setattr(model_probe,"_LAST",None)
    clock=[1000.0];monkeypatch.setattr(model_probe.time,"monotonic",lambda:clock[0])
    calls=[]
    def create(**kwargs):calls.append(kwargs);return SimpleNamespace(usage=None)
    monkeypatch.setattr(llm_service,"_ensure",lambda:SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    assert model_probe.probe()["llm_ok"]
    clock[0]+=299;assert model_probe.probe()["llm_ok"] and len(calls)==1
    clock[0]+=1;assert model_probe.probe()["llm_ok"] and len(calls)==2
    assert calls[0]["max_completion_tokens"]==256 and calls[0]["model"]=="gpt-5.4-mini"


def test_offline_transports_cannot_spend_credit(direct):
    from openai import AuthenticationError
    client=provider.sdk_client()
    with pytest.raises(AuthenticationError):
        client.chat.completions.create(model="gpt-5.4-mini",messages=[{"role":"user","content":"fixture"}])
    client.close()


def test_stream_verification_denial_has_one_nonstream_fallback(direct,monkeypatch):
    from app.services.llm_service import LLMService
    from app.services import langfuse_service
    monkeypatch.setattr(langfuse_service,"get_client",lambda:None)
    service=LLMService();calls=[]
    class Restricted(Exception):status_code=403
    def create(**kwargs):
        calls.append(kwargs)
        if kwargs.get("stream"):raise Restricted("organization must be verified")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Fixture answer"))],usage=None)
    service.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    assert service.complete("fixture","fixture",on_text=lambda value:None)=="Fixture answer"
    assert len(calls)==2 and calls[0]["stream"] and "stream" not in calls[1]
    assert service._streaming_unavailable
