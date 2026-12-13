from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_database_pool_is_sized_for_dashboard_workload():
    # Local dashboards keep 12 + 18; the pool is now configurable so the 512 MB Render image can set 3 + 2.
    source = (ROOT / "backend" / "app" / "db" / "session.py").read_text(encoding="utf-8")
    from app.core.settings import Settings
    fields = Settings.model_fields
    assert fields["db_pool_size"].default == 12 and fields["db_max_overflow"].default == 18
    assert "pool_size=settings.db_pool_size" in source and "max_overflow=settings.db_max_overflow" in source
    dockerfile = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "DB_POOL_SIZE=3" in dockerfile and "DB_MAX_OVERFLOW=2" in dockerfile
    assert "pool_timeout=8" in source
    assert "pool_pre_ping=True" in source


def test_react_strictmode_no_longer_double_fires_startup_requests():
    source = (ROOT / "frontend" / "src" / "main.jsx").read_text(encoding="utf-8")
    assert "<React.StrictMode>" not in source


def test_dashboard_refresh_is_phased_and_guarded():
    source = (ROOT / "frontend" / "src" / "app" / "WorkspaceApp.jsx").read_text(encoding="utf-8") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    assert "refreshInFlight" in source
    assert "const core = await Promise.allSettled" in source
    assert "const data = await Promise.allSettled" in source
    assert "const secondary = await Promise.allSettled" in source
    assert "intervalMs = health?.ready ? 30000 : 2500" in source


def test_auth0_is_restored_when_existing_spa_client_is_available():
    source = (ROOT / "scripts" / "maintenance" / "import_existing_env.py").read_text(encoding="utf-8")
    assert "auth0_ready" in source
    assert 'current["AUTH_MODE"] = "auth0"' in source
    assert 'front_current["VITE_AUTH_MODE"] = "auth0"' in source
    assert 'VITE_AUTH0_CLIENT_ID' in source


def test_health_reports_real_linkage_state():
    source = (ROOT / "backend" / "app" / "api" / "routes.py").read_text(encoding="utf-8")
    for marker in [
        '"llamaparse_configured"', '"pgvector_index_ready"', '"auth0_active"',
        '"auth0_configured"', '"mcp_gateway"', '"mcp_fx_live"', '"database_pool"'
    ]:
        assert marker in source


def test_launcher_starts_backend_before_frontend_and_ui_self_recovers():
    run = (ROOT / "findoc.ps1").read_text(encoding="utf-8")
    app = (ROOT / "frontend" / "src" / "app" / "WorkspaceApp.jsx").read_text(encoding="utf-8") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    assert run.index("Start-Terminal 'FinDoc Backend'") < run.index("Start-Terminal 'FinDoc Frontend'")
    assert "browser will keep retrying automatically" in run
    assert "window.setInterval(() => { refresh(); }" in app


def test_frontend_financial_workspaces_have_backend_routes():
    routes = (ROOT / "backend" / "app" / "api" / "routes.py").read_text(encoding="utf-8")
    api = (ROOT / "frontend" / "src" / "services" / "api.js").read_text(encoding="utf-8")
    expected = [
        "/research/{document_id}/workspace", "/research/{document_id}/statements",
        "/research/{document_id}/trends", "/research/{document_id}/earnings-quality",
        "/research/{document_id}/red-flags", "/research/{document_id}/auditor",
        "/research/{document_id}/guidance", "/research/{document_id}/geography",
        "/research/{document_id}/debt-liquidity",
        "/research/ask-table", "/research/multi-compare",
        "/compare", "/market/fx-dashboard", "/watchlist",
    ]
    for path in expected:
        assert f'"{path}"' in routes or f'"{path}' in routes, path
    for marker in [
        "getResearchWorkspace", "getResearchStatements", "getResearchTrends", "getEarningsQuality",
        "getRedFlags", "getAuditorIntelligence", "getGuidance", "getGeography", "getDebtLiquidity",
        "askTable", "getMultiCompare", "compareDocuments",
        "getFxDashboard", "getWatchlist",
    ]:
        assert marker in api, marker
