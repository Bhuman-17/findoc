"""v1.4.2: OpenAI shut down gpt-5-mini on 11 Dec 2026; FinDoc moves to gpt-5.4-mini. Offline only, no paid calls.

gpt-5.4-mini accepts reasoning_effort none/low/medium/high/xhigh (not "minimal"), max_completion_tokens,
streaming, tools and structured output (developers.openai.com/api/docs/models/gpt-5.4-mini).
"""
import json
import re
from pathlib import Path

import httpx

from app.core import model_provider as provider
from app.core.settings import Settings, settings
from test_model_provider import direct  # noqa: F401  (pytest fixture)

ROOT = Path(__file__).resolve().parents[3]
ACCEPTED_EFFORTS = {"none", "low", "medium", "high", "xhigh"}


def test_defaults_name_gpt_5_4_mini_and_keep_embeddings(monkeypatch):
    for name in ("LLM_PROVIDER", "OPENAI_LLM_MODEL", "AZURE_OPENAI_LLM_DEPLOYMENT", "LLM_INPUT_USD_PER_1M", "LLM_OUTPUT_USD_PER_1M"):
        monkeypatch.delenv(name, raising=False)
    value = Settings(_env_file=None, llm_provider="openai", openai_api_key="fixture-only")
    assert value.llm_model == "gpt-5.4-mini"
    assert Settings(_env_file=None).azure_openai_llm_deployment == "gpt-5.4-mini"
    assert value.embedding_model == "text-embedding-3-small" and value.embed_dim == 1536
    assert (value.llm_input_usd_per_1m, value.llm_output_usd_per_1m) == (0.75, 4.50)


def test_cost_ledger_uses_gpt_5_4_mini_prices(monkeypatch):
    from app.services.cost_ledger import cost_usd
    monkeypatch.setattr(settings, "llm_input_usd_per_1m", Settings.model_fields["llm_input_usd_per_1m"].default)
    monkeypatch.setattr(settings, "llm_output_usd_per_1m", Settings.model_fields["llm_output_usd_per_1m"].default)
    assert cost_usd({"input_tokens": 1_000_000, "output_tokens": 0}) == 0.75
    assert cost_usd({"input_tokens": 0, "output_tokens": 1_000_000}) == 4.50
    assert round(cost_usd({"input_tokens": 2000, "output_tokens": 500}), 6) == 0.00375


def test_openai_payload_never_sends_minimal_or_sampling_knobs(direct, monkeypatch):  # noqa: F811
    payloads = []

    def respond(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "fixture", "object": "chat.completion", "created": 1, "model": "gpt-5.4-mini",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}, request=request)

    monkeypatch.setattr(provider, "_offline_transport",
                        lambda asynchronous=False: {"http_client": (httpx.AsyncClient if asynchronous else httpx.Client)(
                            transport=httpx.MockTransport(respond))})
    from app.services.llm_service import LLMService
    service = LLMService()
    try:
        # The planner/composer/general settings default to "minimal"; gpt-5.4-mini does not list it.
        for effort in ("minimal", "low", None):
            assert service.complete("Fixture", "question", temperature=0.3, reasoning_effort=effort) == "ok"
        assert service.complete("Fixture", "extract", temperature=0, max_completion_tokens=6000) == "ok"
    finally:
        service.client.close()
    assert payloads
    for body in payloads:
        assert body["model"] == "gpt-5.4-mini"
        assert body["reasoning_effort"] in ACCEPTED_EFFORTS and body["reasoning_effort"] == "low"
        assert 256 <= body["max_completion_tokens"] <= 128_000
        assert not {"temperature", "top_p", "max_tokens"} & set(body)


def test_no_runtime_file_still_names_the_retired_model():
    """Comments may record the shutdown; no code or config line may still select gpt-5-mini."""
    files = [*sorted((ROOT / "backend" / "app").rglob("*.py")), ROOT / ".env.example",
             ROOT / "frontend" / "src" / "features" / "v1" / "ArchitectureFlow.jsx"]
    offenders = [f"{p.relative_to(ROOT)}:{n}" for p in files if p.exists()
                 for n, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1)
                 if "gpt-5-mini" in line.lower() and not line.lstrip().startswith(("#", "//"))]
    assert offenders == []


def test_tool_calls_send_effort_none_only_for_gpt_5_x_models():
    assert provider.tool_call_options("gpt-5.4-mini") == {"reasoning_effort": "none"}
    assert provider.tool_call_options("gpt-5.1") == {"reasoning_effort": "none"}
    assert provider.tool_call_options("gpt-5-mini") == {}


def test_front_door_router_payload_with_tools_uses_effort_none(direct, monkeypatch):  # noqa: F811
    """The real router request (LangChain, tools bound) as serialized for OpenAI; mock transport, no paid call."""
    payloads = []

    def respond(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "fixture", "object": "chat.completion", "created": 1, "model": "gpt-5.4-mini",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "A concept answer."}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}, request=request)

    monkeypatch.setattr(provider, "_offline_transport",
                        lambda asynchronous=False: {"http_client": (httpx.AsyncClient if asynchronous else httpx.Client)(
                            transport=httpx.MockTransport(respond))})
    from app.chat import models, router
    monkeypatch.setattr(models, "_FACTORY", None)
    router.decide("Explain financial diversification", document_labels=[])
    assert payloads and payloads[0]["tools"]
    assert payloads[0]["model"] == "gpt-5.4-mini" and payloads[0]["reasoning_effort"] == "none"
    assert not {"temperature", "top_p", "max_tokens"} & set(payloads[0])
