from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_v5_research_modules_and_endpoints_present():
    svc = text("backend/app/services/research_service.py")
    routes = text("backend/app/api/routes.py")
    for fn in [
        "workspace", "statements", "trends", "ratios_cashflow", "working_capital",
        "earnings_quality", "red_flags", "auditor_intelligence", "guidance", "geography",
        "debt_liquidity", "evidence_graph", "questions", "change_detection",
        "document_consistency", "contradictions", "multi_compare",
        "ask_table", "executive_brief"
    ]:
        assert f"def {fn}" in svc
    for path in [
        "working-capital", "earnings-quality", "red-flags", "auditor", "guidance", "geography",
        "debt-liquidity", "evidence-graph", "change-detection", "consistency", "contradictions",
        "multi-compare", "ask-table", "brief-export"
    ]:
        assert path in routes


def test_v5_exports_include_four_formats():
    export = text("backend/app/services/research_export_service.py")
    for fmt in ["pdf", "docx", "xlsx", "pptx"]:
        assert f'fmt == "{fmt}"' in export or f'"{fmt}"' in export


def test_v5_frontend_workspaces_present():
    app = text("frontend/src/app/WorkspaceApp.jsx") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    # Workspaces are rendered by components that App imports and mounts.
    research = text("frontend/src/features/research/ResearchWorkspace.jsx")
    portfolio = text("frontend/src/features/portfolio/PortfolioWorkspace.jsx")
    for module in ("ResearchWorkspace", "PortfolioWorkspace"):
        assert f'import {{ {module} }} from' in app
        assert f'<{module}\n' in app or f'<{module} ' in app
    # MASTER RUN 2 navigation (pages/pageData.mjs): report analysis panels open per document in My reports;
    # Markets today and Compare companies are their own pages.
    nav = text("frontend/src/features/pages/pageData.mjs")
    for label in ("Ask FinDoc", "Markets today", "Investment Board", "Portfolio check-up", "Compare companies", "My reports"):
        assert label in nav
    for label in ("Financial Statements", "Earnings Quality", "Auditor Intelligence", "Evidence Graph"):
        assert label in research
    for label in ("Compare 2–10 reports", "Annual report / filing change detector"):
        assert label in portfolio


def test_v5_fx_and_company_overview_mcp_present():
    app = text("frontend/src/app/WorkspaceApp.jsx") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    mcp = text("mcp-server/server.py")
    assert "USD" in app and "EUR" in app and "SGD" in app
    assert "/tools/company-overview" in mcp


def test_v5_guardrail_contracts_keep_non_financial_queries_out():
    guard = text("backend/app/services/guardrails/financial.py")
    lowered = guard.lower()
    # At least the strong deterministic/semantic policy must explicitly cover these classes.
    assert "sport" in lowered or "cricket" in lowered
    assert "real estate" in lowered or "2bhk" in lowered or "apartment" in lowered
    assert "weather" in lowered
    assert "recipe" in lowered or "cooking" in lowered


def test_v5_version_markers():
    pyproject = text("backend/pyproject.toml")
    assert 'version = "5.0.0"' in pyproject
    assert "python-pptx" in pyproject
