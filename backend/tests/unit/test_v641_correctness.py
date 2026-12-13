"""v6.4.1 incident regressions captured from the October 11 Windows E2E session.

These are deliberately behavioral rather than screenshots/source-label assertions.
"""
from pathlib import Path
import importlib.util

import httpx
import pytest
from fastapi import HTTPException

from app.services.router_service import query_router
from app.services.mcp_service import financial_mcp
from app.services.guardrails.financial import FinancialGuardrails
from app.services.handoff_service import HandoffService

ROOT = Path(__file__).resolve().parents[3]


def test_gold_intent_has_precedence_over_fx_and_hybrid():
    for question in (
        "What is the rate of gold?",
        "What is the price of gold today?",
        "Convert current gold price from USD to INR per 10g",
    ):
        assert query_router.route(question).route == "MCP", question
        assert financial_mcp._tool_kind(question) == "gold", question
        assert financial_mcp.should_use(question), question


def test_fx_intent_stays_fx_not_gold():
    assert financial_mcp._tool_kind("What is the USD/INR exchange rate?") == "fx"


def test_chart_request_stays_financial_and_not_random_roe():
    assert query_router.route("Give me a graph of BMW revenue growth").route == "HYBRID"
    assert query_router.route("Plot Mercedes revenue trend").route == "HYBRID"


def test_finance_followup_and_comparables_not_out_of_scope():
    guard = FinancialGuardrails()
    for query in (
        "Create a markdown table comparing the two companies and give five conclusions",
        "What are the comparable metrics for BMW versus Mercedes-Benz Group?",
        "Identify unusual financial movements that merit analyst review",
    ):
        assert guard.check_input(query, has_document_scope=True).allowed, query


def test_verified_answer_does_not_escalate_on_heuristic_warning():
    should, _ = HandoffService().should_handoff(route="SQL", explicit=False, confidence=.96,
        no_evidence=False, numeric_verified=False, citation_verified=True)
    assert not should
    should, _ = HandoffService().should_handoff(route="HYBRID", explicit=False, confidence=.96,
        no_evidence=False, numeric_verified=False, citation_verified=True, conflicting_evidence=True)
    assert should


def _gateway():
    spec = importlib.util.spec_from_file_location("findoc_gold_gateway_test", ROOT / "mcp-server" / "server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.asyncio
async def test_gold_provider_fallback_is_a_gold_quote(monkeypatch):
    module = _gateway()
    class StubReply:
        text = "Symbol,Date,Time,Open,High,Low,Close,Volume\nXAUUSD,2026-10-10,12:00,2900,3100,2900,3040,N/D"
        def raise_for_status(self): pass
        def json(self): raise ValueError("spot provider unavailable")
    class FakeClient:
        def __init__(self,*a,**kw):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*a):pass
        async def get(self,url,**kw):
            if "gold-api" in url: raise httpx.ConnectError("offline")
            return StubReply()
    monkeypatch.setattr(module.httpx,"AsyncClient",FakeClient)
    data=await module.gold()
    assert data["price_usd_per_oz"]==3040
    assert "Stooq" in data["provider"]
    assert data["quote_type"]=="delayed_or_close"


@pytest.mark.asyncio
async def test_gold_unavailable_does_not_expose_localhost(monkeypatch):
    module=_gateway()
    class FakeClient:
        def __init__(self,*a,**kw):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*a):pass
        async def get(self,url,**kw):raise httpx.ConnectError("private-proxy-host")
    monkeypatch.setattr(module.httpx,"AsyncClient",FakeClient)
    with pytest.raises(HTTPException) as error:
        await module.gold()
    assert error.value.status_code==503
    assert "private-proxy-host" not in error.value.detail
    assert "unavailable" in error.value.detail.lower()


def test_single_fin_is_mounted_for_all_workspace_views():
    code=(ROOT / "frontend/src/app/WorkspaceApp.jsx").read_text(encoding="utf-8")
    dock=(ROOT / "frontend/src/fin/FinDock.jsx").read_text(encoding="utf-8")
    provider=(ROOT / "frontend/src/fin/FinProvider.jsx").read_text(encoding="utf-8")
    entry=(ROOT / "frontend/src/main.jsx").read_text(encoding="utf-8")
    chat=(ROOT / "frontend/src/features/chat/ChatComponents.jsx").read_text(encoding="utf-8")
    assert '<FinProvider>' in entry and 'useFinVoice(' in provider
    assert "import FinDock from '../fin/FinDock'" in code
    assert code.count('<FinDock ') == 1  # not multiplied per workspace/modal
    assert "workspaceView === 'assistant'" in dock and "'during-ingestion'" in dock
    assert 'showCompare' in code and 'modalOpen={Boolean(' in code
    assert 'showCrew' not in code  # Crew was explicitly retired; the single Fin dock remains.
    assert 'GeneratedChart chart={message.chart}' in chat


def test_stored_focus_is_not_conversation_memory_reset():
    code=(ROOT / "frontend/src/app/WorkspaceApp.jsx").read_text(encoding="utf-8")
    focus_effect=code.split('useEffect(() => { setSelectedFinMetric(null); setResearchData(null);',1)[1].split('}, [selectedDocumentId]);',1)[0]
    assert 'setMessages([])' not in focus_effect
    assert 'setConversationId(null)' not in focus_effect


def test_ui_selection_context_is_propagated_with_authorization_intact():
    schema = (ROOT / "backend/app/schemas/api.py").read_text(encoding="utf-8")
    api = (ROOT / "backend/app/api/routes.py").read_text(encoding="utf-8")
    frontend = (ROOT / "frontend/src/app/WorkspaceApp.jsx").read_text(encoding="utf-8") + (ROOT / "frontend/src/features/chat/createChatSubmission.js").read_text(encoding="utf-8")
    orchestrator = (ROOT / "backend/app/services/orchestrator_service.py").read_text(encoding="utf-8")
    assert "workspace_context: dict[str, Any]" in schema
    assert api.count("workspace_context=request.workspace_context") == 2
    assert "_assert_document_access" in api
    # Phase 1 appends board_declined after the revision; the revision must still be sent.
    assert "workspace_context: {...finContext, contextRevision:workspaceContext.contextRevision || 0" in frontend
    assert "selectedAt:Date.now()" in frontend
    assert 'selected = ui.get("selection") if isinstance(ui.get("selection"), dict) else {}' in orchestrator
    assert "labels_map.get(focus_id" in orchestrator
    assert "time.time() * 1000 - selected_time" in orchestrator
