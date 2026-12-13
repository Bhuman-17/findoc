"""Only provider-specific client boundary. Construction makes no model requests."""
import re

from app.core.settings import settings


def _offline_transport(asynchronous=False):
    """Default offline campaigns cannot accidentally spend a developer's credit."""
    import os
    if os.environ.get("FINDOC_CLOUD_IO_DISABLED", "").lower() not in {"1", "true"}:
        return {}
    import httpx
    loopback={'127.0.0.1','localhost','::1'}
    def denied(request):
        return httpx.Response(401,json={'error':{'message':'Offline fixture transport; external model I/O disabled','type':'invalid_request_error','code':'offline_test'}},request=request)
    if asynchronous:
        class ScopedAsync(httpx.AsyncBaseTransport):
            def __init__(self):self.local=httpx.AsyncHTTPTransport(retries=0)
            async def handle_async_request(self,request):
                if request.url.host in loopback:return await self.local.handle_async_request(request)
                return denied(request)
            async def aclose(self):await self.local.aclose()
        return {'http_client':httpx.AsyncClient(transport=ScopedAsync())}
    class ScopedSync(httpx.BaseTransport):
        def __init__(self):self.local=httpx.HTTPTransport(retries=0)
        def handle_request(self,request):
            if request.url.host in loopback:return self.local.handle_request(request)
            return denied(request)
        def close(self):self.local.close()
    return {'http_client':httpx.Client(transport=ScopedSync())}


def normalize_chat_options(options):
    """GPT-5 requests never send sampling knobs, legacy token names or tiny reasoning budgets."""
    result=dict(options)
    model=str(result.get('model') or settings.llm_model)
    if model.lower().startswith('gpt-5'):
        result.pop('temperature',None);result.pop('top_p',None)
        legacy=result.pop('max_tokens',None)
        limit=result.get('max_completion_tokens') or legacy or 3000
        result['max_completion_tokens']=max(256,int(limit))
        if settings.llm_provider=='openai':result['reasoning_effort']='low'
    return result


def tool_call_options(model=None):
    """Extra request options for a Chat Completions call that carries function tools.

    GPT-5.1 and later (e.g. gpt-5.4-mini) reject function tools combined with reasoning_effort
    on /v1/chat/completions unless the effort is "none" (verified 13 Dec 2026: HTTP 400,
    param reasoning_effort). The retired original GPT-5 mini accepted "low"; older names keep their effort.
    """
    name=str(model or settings.llm_model).lower()
    return {'reasoning_effort':'none'} if re.match(r'gpt-5\.\d',name) else {}


def completion_options(limit=3000):
    return normalize_chat_options({'model':settings.llm_model,'max_completion_tokens':limit})




def environment_names():
    """Transport override names only; never their values."""
    import os
    watched=('OPENAI_BASE_URL','OPENAI_API_BASE','HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY','http_proxy','https_proxy','all_proxy','no_proxy')
    return sorted(name for name in watched if name in os.environ)


def sdk_client(*, asynchronous=False, timeout=120):
    if not settings.model_configured:
        return None
    import logging
    logging.getLogger(__name__).info('Model transport environment names set: %s', ', '.join(environment_names()) or '(none)')
    from openai import OpenAI, AsyncOpenAI, AzureOpenAI, AsyncAzureOpenAI
    common = {"timeout": timeout, "max_retries": 0, **_offline_transport(asynchronous)}
    if settings.llm_provider == "openai":
        return (AsyncOpenAI if asynchronous else OpenAI)(api_key=settings.openai_api_key, base_url=settings.model_endpoint, **common)
    return (AsyncAzureOpenAI if asynchronous else AzureOpenAI)(api_key=settings.azure_openai_api_key,
        azure_endpoint=settings.azure_openai_endpoint, api_version=settings.azure_openai_api_version, **common)


def langchain_chat(effort=None):
    from langchain_openai import ChatOpenAI, AzureChatOpenAI
    common = {"timeout": 30, "max_retries": 1, **_offline_transport()}
    if common.get("http_client"):
        common["http_async_client"] = _offline_transport(True)["http_client"]
    if settings.llm_provider == "openai":
        return ChatOpenAI(model=settings.llm_model, api_key=settings.openai_api_key,
                          reasoning_effort="low", max_completion_tokens=3000, base_url=settings.model_endpoint, **common)
    if effort:common["reasoning_effort"] = effort
    elif not settings.llm_model.startswith("gpt-5"):common["temperature"] = 0
    return AzureChatOpenAI(azure_endpoint=settings.azure_openai_endpoint, api_key=settings.azure_openai_api_key,
        api_version=settings.azure_openai_api_version, azure_deployment=settings.llm_model, **common)


def langchain_embeddings():
    from langchain_openai import OpenAIEmbeddings, AzureOpenAIEmbeddings
    common = {"model": settings.embedding_model, "dimensions": 1536, "max_retries": 1, **_offline_transport()}
    if common.get("http_client"):
        common["http_async_client"]=_offline_transport(True)["http_client"]
    if settings.llm_provider == "openai":
        return OpenAIEmbeddings(api_key=settings.openai_api_key, base_url=settings.model_endpoint, **common)
    return AzureOpenAIEmbeddings(api_key=settings.azure_openai_api_key, azure_endpoint=settings.azure_openai_endpoint,
        openai_api_version=settings.azure_openai_api_version, azure_deployment=settings.embedding_model, **common)


def llama_embeddings(**kwargs):
    offline=_offline_transport()
    if offline:offline["async_http_client"]=_offline_transport(True)["http_client"]
    kwargs={**offline, **kwargs}
    if settings.embed_dim != 1536:
        raise ValueError("FinDoc requires the existing 1536-dimensional embedding schema")
    if settings.llm_provider == "openai":
        from llama_index.embeddings.openai import OpenAIEmbedding
        return OpenAIEmbedding(model=settings.embedding_model, api_key=settings.openai_api_key,
                               dimensions=1536, max_retries=1, api_base=settings.model_endpoint, **kwargs)
    from llama_index.embeddings.azure_openai import AzureOpenAIEmbedding
    return AzureOpenAIEmbedding(model=settings.embedding_model, deployment_name=settings.embedding_model,
        api_key=settings.azure_openai_api_key, azure_endpoint=settings.azure_openai_endpoint,
        api_version=settings.azure_openai_api_version, max_retries=1, **kwargs)


def llama_chat():
    kwargs=_offline_transport()
    if kwargs:kwargs['async_http_client']=_offline_transport(True)['http_client']
    if settings.llm_provider == "openai":
        from llama_index.llms.openai import OpenAI
        class BoundedOpenAI(OpenAI):
            def _get_model_kwargs(self,**options):
                return normalize_chat_options(super()._get_model_kwargs(**options))
        return BoundedOpenAI(model=settings.llm_model, api_key=settings.openai_api_key,
            api_base=settings.model_endpoint,max_retries=1,max_tokens=3000,temperature=1,
            additional_kwargs={"reasoning_effort":"low"}, **kwargs)
    from llama_index.llms.azure_openai import AzureOpenAI
    class BoundedAzure(AzureOpenAI):
        def _get_model_kwargs(self,**options):
            return normalize_chat_options(super()._get_model_kwargs(**options))
    return BoundedAzure(engine=settings.llm_model,model=settings.llm_model,api_key=settings.azure_openai_api_key,
        azure_endpoint=settings.azure_openai_endpoint,api_version=settings.azure_openai_api_version,
        max_retries=1,max_tokens=3000,temperature=1 if settings.llm_model.startswith("gpt-5") else 0,**kwargs)
