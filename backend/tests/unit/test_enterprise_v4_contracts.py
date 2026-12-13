from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_first_class_comparison_service_exists():
    src = read("backend/app/services/comparison_service.py")
    assert "COMPARISON_METRICS" in src
    assert "Not directly comparable" in src
    assert "Reported" in src
    assert "Derived" in src
    assert "suggested_questions" in src
    assert "Never call a company 'better' overall" in src


def test_comparison_route_uses_new_service():
    src = read("backend/app/api/routes.py")
    assert 'from app.services.comparison_service import compare_documents as build_document_comparison' in src
    assert '@router.get("/compare")' in src
    assert 'include_ai' in src


def test_fx_dashboard_supports_usd_eur_sgd():
    src = read("backend/app/services/mcp_service.py")
    assert 'bases = ("USD", "EUR", "SGD")' in src
    assert 'async def fx_dashboard' in src
    routes = read("backend/app/api/routes.py")
    assert '@router.get("/market/fx-dashboard")' in routes


def test_home_and_compare_ui_contracts():
    src = read("frontend/src/app/WorkspaceApp.jsx") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    # Design v2: exchange-rate tiles moved to Markets & news, labelled in plain words (no "MCP").
    assert "<span>Exchange rates</span>" in src and "fx-board fx-tiles" in src
    assert "Auto Compare" in src
    assert "Normalized financial scorecard" in src
    assert "Reported · Derived · Not disclosed · Not comparable" in src
    assert "Compare any two financial reports" in src
    # Upload controls moved into ComparisonLab in the v6.5 component extraction.
    comparison = read("frontend/src/features/compare/ComparisonLab.jsx")
    assert "import ComparisonLab from '../features/compare/ComparisonLab'" in src
    assert '<ComparisonLab ' in src
    assert "Upload report A" in comparison and "Upload report B" in comparison


def test_bootstrap_repairs_missing_postgres_role():
    src = read("scripts/maintenance/bootstrap.py")
    assert "_admin_candidates" in src
    assert "_ensure_app_role" in src
    assert "Created configured application role" in src
    assert "CREATE EXTENSION IF NOT EXISTS vector" in src


def test_structured_metrics_are_segment_aware():
    src = read("backend/app/services/structured_extraction_service.py")
    assert '"segment":' in src
    assert '"scope": "consolidated|standalone|segment|other"' in src
    assert '"R&D Intensity"' in src
    assert '"Capex Intensity"' in src
    assert '"EBIT Margin"' in src
