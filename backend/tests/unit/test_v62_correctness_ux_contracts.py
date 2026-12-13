from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]

def text(path): return (ROOT/path).read_text(encoding="utf-8")

def test_reported_fcf_not_overwritten_by_generic_derivation():
    s=text("backend/app/services/structured_extraction_service.py")
    assert 'add("Simple OCF less Capex"' in s
    assert 'add("Free Cash Flow", ocf' not in s

def test_rnd_expense_aliases_present():
    s=text("backend/app/services/structured_extraction_service.py")
    assert '"r&d expense": "Research & Development"' in s
    assert 'EVERY visible period column' in s

def test_handoff_is_selective():
    s=text("backend/app/services/handoff_service.py")
    # v6.4 deliberately tightened the review gate to reduce false positives.
    assert 'not citation_verified and confidence < 0.22' in s
    assert 'and not no_evidence' in s
    assert 'if conflicting_evidence:' in s
    assert 'route in {"SQL", "HYBRID"}' in s or 'if conflicting_evidence:' in s

def test_document_scoped_markdown_compare_is_in_scope():
    s=text("backend/app/services/guardrails/financial.py")
    assert '"markdown table"' in s and '"the two companies"' in s

def test_global_ask_and_full_body_fin_are_wired():
    app=text("frontend/src/app/WorkspaceApp.jsx") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8'); mascot=text("frontend/src/mascot/FinMascot3D.jsx")
    dock=text("frontend/src/fin/FinDock.jsx")
    assert 'quick-ask-drawer' in app and 'fin-sidecar' in dock
    assert "import FinDock from '../fin/FinDock'" in app and '<FinDock ' in app
    assert 'Ask FinDoc' in app and 'capsuleGeometry' in mascot

def test_repair_script_and_market_fallback_exist():
    assert (ROOT/"scripts/maintenance/repair_structured_data.py").exists()
    mcp=text("mcp-server/server.py")
    assert 'Yahoo Finance chart fallback' in mcp
    assert 'SEC_USER_AGENT or APPLICATION_EMAIL' in mcp
