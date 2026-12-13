from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def read(path):
    return (ROOT / path).read_text(encoding='utf-8')


def test_admin_monitoring_is_role_gated():
    routes = read('backend/app/api/routes.py')
    ui = read('frontend/src/app/WorkspaceApp.jsx') + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    assert 'Depends(require_role("Admin"))' in routes
    assert 'Depends(require_permission("review:write"))' in routes
    assert 'isAdmin && <div className="top-token-usage"' in ui
    assert '{isAdmin && <button aria-label="Admin console"' in ui            # v1 design wording; still admin-only
    assert "workspaceView === 'admin' && isAdmin && <AdminConsole" in ui
    assert "isAdmin?['sources','evidence','sql','audit']:['sources','evidence']" in ui


def test_gold_is_finance_and_routes_to_mcp_contract():
    guard = read('backend/app/services/guardrails/financial.py')
    router = read('backend/app/services/router_service.py')
    mcp = read('backend/app/services/mcp_service.py')
    server = read('mcp-server/server.py')
    assert '"gold price"' in guard
    assert '"gold price"' in router and 'RouteDecision("MCP"' in router
    assert 'return "gold"' in mcp
    assert '@app.get("/tools/gold")' in server


def test_soft_judge_score_alone_does_not_force_handoff_contract():
    """Soft judge scores are telemetry, not independent handoff triggers.

    v6.4 retains explicit requests, unresolved conflicting financial evidence,
    confirmed material conflicts, and severe citation failures in the final review gate.
    """
    handoff = read('backend/app/services/handoff_service.py')
    assert 'if explicit or route == "HANDOFF":' in handoff
    assert 'if conflicting_evidence:' in handoff
    assert 'if not numeric_verified and route in {"SQL", "HYBRID"} and not no_evidence:' not in handoff
    assert 'if not citation_verified and confidence < 0.22 and route in {"RAG", "SQL", "HYBRID"} and not no_evidence:' in handoff
    assert 'if confidence < settings.handoff_confidence_threshold' not in handoff
    assert 'soft_quality_low' not in handoff


def test_fin_mascot_and_market_ribbon_assets_exist():
    ui = read('frontend/src/app/WorkspaceApp.jsx') + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    dock = read('frontend/src/fin/FinDock.jsx')
    provider = read('frontend/src/fin/FinProvider.jsx')
    ribbon = read('frontend/src/features/market/MarketRibbon.jsx')
    assert "import FinDock from '../fin/FinDock'" in ui and '<FinDock ' in ui
    assert 'FinMascot3D' in dock and 'useFinActivity' in provider
    assert "import MarketRibbon from '../features/market/MarketRibbon'" in ui
    assert 'function MarketRibbon' in ribbon
    asset_dir = ROOT / 'frontend/src/assets/fin'
    assert len(list(asset_dir.glob('*.webp'))) >= 15


def test_document_owner_column_and_scope_filter_exist():
    models = read('backend/app/db/models.py')
    routes = read('backend/app/api/routes.py')
    assert 'owner_sub' in models
    assert 'DocumentRecord.owner_sub == user.sub' in routes

def test_retired_crew_is_absent_and_board_is_available():
    routes = read('backend/app/api/routes.py')
    ui = read('frontend/src/app/WorkspaceApp.jsx') + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    assert '/crew/run' not in routes and 'AI Research Crew' not in ui
    assert 'CrewModal' not in ui and 'runCrew' not in read('frontend/src/services/api.js')
    assert 'InvestmentBoardWorkspace' in ui
