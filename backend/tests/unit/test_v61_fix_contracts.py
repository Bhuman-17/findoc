from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]

def read(path): return (ROOT/path).read_text(encoding='utf-8')

def test_reviewer_is_owner_scoped_and_admin_console_stays_admin_only():
    auth=read('backend/app/services/auth_service.py')
    routes=read('backend/app/api/routes.py')
    ui=read('frontend/src/app/WorkspaceApp.jsx') + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    from app.services.auth_service import permissions_for_roles
    for role in ('Reviewer','Admin'):
        assert not {'docs:read_all','docs:delete_all'} & set(permissions_for_roles((role,)))
    assert 'has_permission(user, "docs:read_all")' in routes
    assert 'has_permission(user, "docs:delete_all")' in routes
    assert 'showArchitecture && isAdmin' in ui

def test_company_fallback_retrieval_is_owner_filtered():
    fusion=read('backend/app/services/retrieval/fusion.py')
    assert 'DocumentRecord.owner_sub == owner_sub' in fusion
    assert 'owner_sub and not allow_all and not document_id' in fusion
    assert 'return []' in fusion

def test_mascot_uses_real_stage_and_result_mapping():
    ui=read('frontend/src/app/WorkspaceApp.jsx') + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    mood=read('frontend/src/mascot/finMood.js')
    assert 'moodForStage(event.stage)' in ui
    assert 'moodForResult(p)' in ui
    assert "setTimeout(()=>setFinMood('confident'),350)" not in ui
    mood+=read('frontend/src/fin/finState.js')
    for stage in ('guardrails','routing','retrieval','evaluation'):
        assert stage in mood

def test_desktop_shell_has_no_empty_inspector_column():
    css=read('frontend/src/app/styles/layout.css')
    assert '.app-shell{height:100vh' in css
    assert '.app-shell.view-assistant{grid-template-columns:' in css
    assert 'grid-template-columns:244px minmax(0,1fr)' in css

def test_missing_margin_is_not_rendered_as_zero():
    ui=read('frontend/src/app/WorkspaceApp.jsx') + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    # MASTER RUN 4: the v1 My reports page replaced the old KPI tiles; a figure that is not in the report is listed
    # under "Not in this report" and never drawn as a number (keyNumbers skips non-finite values).
    v1 = (Path(__file__).resolve().parents[3] / 'frontend/src/features/v1').joinpath('ReportsPage.jsx').read_text(encoding='utf-8')
    data = (Path(__file__).resolve().parents[3] / 'frontend/src/features/v1').joinpath('reportsData.mjs').read_text(encoding='utf-8')
    assert "Not in this report:" in v1 and "missingMetrics(" in v1
    assert "!Number.isFinite(Number(m.value))" in data
