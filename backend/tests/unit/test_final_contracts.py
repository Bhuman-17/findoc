from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]


def test_api_routes_have_no_duplicate_method_path_pairs():
    text = (ROOT / "backend" / "app" / "api" / "routes.py").read_text(encoding="utf-8")
    pairs = re.findall(r'@router\.(get|post|patch|delete|put)\("([^"]+)"', text)
    assert len(pairs) == len(set(pairs)), "Duplicate FastAPI route registrations found"


def test_async_ingestion_contract_is_present():
    api = (ROOT / "frontend" / "src" / "services" / "api.js").read_text(encoding="utf-8")
    app = (ROOT / "frontend" / "src" / "app" / "WorkspaceApp.jsx").read_text(encoding="utf-8") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    routes = (ROOT / "backend" / "app" / "api" / "routes.py").read_text(encoding="utf-8")
    assert "startDocumentUpload" in api
    assert "waitForIngestionJob" in api
    assert "/api/documents/ingestion/" in api
    assert 'findoc.activeIngestionJob' in app
    assert '@router.get("/documents/ingestion/{job_id}")' in routes


def test_ingestion_pipeline_stages_are_visible_in_ui():
    app = (ROOT / "frontend" / "src" / "app" / "WorkspaceApp.jsx").read_text(encoding="utf-8") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    stages = (ROOT / "frontend" / "src" / "features" / "shared" / "financeUI.js").read_text(encoding="utf-8")
    assert 'ingestionStages' in app and "from '../features/shared/financeUI'" in app
    for stage in ["llamaparse", "extraction", "chunking", "persisting", "vector", "structured", "quality", "complete"]:
        assert f"id: '{stage}'" in stages


def test_workspace_tabs_and_smart_vs_strict_source_selection_exist():
    """Smart Context replaced the old auto-detect-only scope in v6.4.

    The selected report must remain available as an explicit strict boundary,
    while the default mode can consider other authorized workspace reports.
    """
    app = (ROOT / "frontend" / "src" / "app" / "WorkspaceApp.jsx").read_text(encoding="utf-8") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    orchestrator = (ROOT / "backend" / "app" / "services" / "orchestrator_service.py").read_text(encoding="utf-8")
    for token in [
        "Dashboard", "Ask FinDoc", "Compare two reports", "All uploaded reports",
        "Smart Context · entire workspace", "Selected Only · strict evidence boundary",
    ]:
        assert token in app
    assert "useState('AUTO')" in app
    # MASTER RUN 4: submit() may override scope/document for one call (My reports → Ask); still only in CURRENT scope.
    assert "scopeMode === 'CURRENT' ? (focusDocumentId || null) : null" in app
    assert "const scopeMode = opts.scopeMode || questionScope;" in app
    assert "scope_mode: scopeMode" in app
    # v6.5 Smart Context ranks named/selected authorized reports rather than
    # blindly loading every workspace document on each question.
    assert 'records = _latest_document_records(user_sub, allow_all=allow_all)' in orchestrator
    assert 'selected = focused_document_id if focused_document_id in authorized else None' in orchestrator
    assert 'return list(dict.fromkeys(matches))[:8]' in orchestrator
    assert 'if selected:' in orchestrator and 'return [selected]' in orchestrator


def test_guardrail_route_is_user_visible_not_generic_error():
    schema = (ROOT / "backend" / "app" / "schemas" / "api.py").read_text(encoding="utf-8")
    orch = (ROOT / "backend" / "app" / "services" / "orchestrator_service.py").read_text(encoding="utf-8")
    ui = (ROOT / "frontend" / "src" / "app" / "WorkspaceApp.jsx").read_text(encoding="utf-8") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    assert '"GUARDRAIL"' in schema
    assert 'route="GUARDRAIL"' in orch
    route_meta = (ROOT / "frontend" / "src" / "features" / "shared" / "financeUI.js").read_text(encoding="utf-8")
    chat = (ROOT / "frontend" / "src" / "features" / "chat" / "ChatComponents.jsx").read_text(encoding="utf-8")
    assert "import { SourceCard, EvidenceCard, AuditPanel, RichAnswer, Message }" in ui
    assert '<Message ' in ui
    assert "Safety Guardrail" in route_meta
    assert "Request outside FinDoc scope" in (ROOT / "frontend/src/features/chat/answerPresentation.js").read_text(encoding="utf-8")


def test_filename_year_regex_handles_underscores():
    ingestion = (ROOT / "backend" / "app" / "services" / "ingestion_service.py").read_text(encoding="utf-8")
    assert r'(?<!\d)(20\d{2})(?!\d)' in ingestion


def test_token_usage_is_exposed_in_audit_and_ui():
    llm = (ROOT / "backend" / "app" / "services" / "llm_service.py").read_text(encoding="utf-8")
    orch = (ROOT / "backend" / "app" / "services" / "orchestrator_service.py").read_text(encoding="utf-8")
    ui = (ROOT / "frontend" / "src" / "app" / "WorkspaceApp.jsx").read_text(encoding="utf-8") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    for token in ["input_tokens", "output_tokens", "total_tokens", "llm_calls"]:
        assert token in llm
    assert "token_usage" in orch
    assert "usage_snapshot" in orch
    chat = (ROOT / "frontend" / "src" / "features" / "chat" / "ChatComponents.jsx").read_text(encoding="utf-8")
    assert 'AuditPanel' in ui and '<AuditPanel ' in ui
    assert "token-usage-pill" in chat
    assert "LLM total tokens" in chat


def test_knowledge_base_delete_contract_is_present_and_visible():
    api = (ROOT / "backend" / "app" / "api" / "routes.py").read_text(encoding="utf-8")
    service = (ROOT / "backend" / "app" / "services" / "document_delete_service.py").read_text(encoding="utf-8")
    frontend_api = (ROOT / "frontend" / "src" / "services" / "api.js").read_text(encoding="utf-8")
    ui = (ROOT / "frontend" / "src" / "app" / "WorkspaceApp.jsx").read_text(encoding="utf-8") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    ui += (ROOT / "frontend" / "src" / "features" / "v1" / "ReportsPage.jsx").read_text(encoding="utf-8")   # v1 documents panel (MASTER RUN 4)
    assert '@router.delete("/documents/{document_id}")' in api
    assert "delete_knowledge_base" in service
    assert "pgvector" in service.lower()
    assert "deleteDocument" in frontend_api
    assert "document-delete" in ui
    assert "Delete knowledge base?" in ui
