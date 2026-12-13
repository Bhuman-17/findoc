from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

def source(path):
    return (ROOT / path).read_text(encoding="utf-8")

def test_review_gate_requires_unresolved_problem():
    code = source("backend/app/services/handoff_service.py")
    assert 'if conflicting_evidence:' in code
    assert 'if confidence < settings.handoff_confidence_threshold' not in code
    assert 'not numeric_verified and route in {"SQL", "HYBRID"} and not no_evidence' not in code

def test_fin_result_respects_final_checks_without_synthetic_alarm():
    import subprocess
    script = """
    import {moodForResult,moodForStage} from './frontend/src/fin/finState.js';
    import assert from 'node:assert/strict';
    assert.equal(moodForResult({route:'SQL',evidence:[{}],audit:{numeric_verification:{verified:false},citation_verification:{verified:true}}}),'cautious');
    assert.notEqual(moodForResult({route:'SQL',evidence:[{}],audit:{}}),'confident');
    assert.notEqual(moodForStage('complete'),'confident');
    """
    subprocess.run(['node','--input-type=module','-e',script],cwd=ROOT,check=True,capture_output=True)


def test_voice_retries_and_stt_independent_of_tts():
    ui = source("frontend/src/app/WorkspaceApp.jsx") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    backend = source("backend/app/services/elevenlabs_service.py")
    import subprocess
    assert 'visiblePoll(check' in ui
    subprocess.run(['node','--test','frontend/src/services/visiblePoll.test.mjs'],cwd=ROOT,check=True,capture_output=True)
    assert 'x?.stt_configured ?? x?.configured' in ui
    assert '"stt_configured": self.configured' in backend

def test_smart_mode_resolves_beyond_selected_source():
    ui = source("frontend/src/app/WorkspaceApp.jsx") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    backend = source("backend/app/services/orchestrator_service.py")
    assert "useState('AUTO')" in ui
    # Smart Context may retrieve a named company beyond the current focus
    # without eagerly scanning the entire authorized workspace.
    assert 'if matches:' in backend
    assert 'return list(dict.fromkeys(matches))[:8]' in backend
    assert 'selected = focused_document_id if focused_document_id in authorized else None' in backend
    assert "questionScope === 'CURRENT'" in ui

def test_versions_and_secrets_protected():
    # Validate the current release markers; a 6.4 hard-coded value must not
    # prevent shipping a correctly versioned 6.5 build.
    import json
    import tomllib
    backend_version = tomllib.loads(source('backend/pyproject.toml'))['project']['version']
    frontend_version = json.loads(source('frontend/package.json'))['version']
    assert backend_version == frontend_version == '6.5.0' 
    assert '.env' in source('.gitignore')


def test_backend_fin_expression_respects_final_checks_without_alarm():
    import ast
    module=ast.parse(source('backend/app/services/orchestrator_service.py'))
    function=next(node for node in module.body if isinstance(node,ast.FunctionDef) and node.name=='_fin_result_state')
    future=ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0)
    namespace={}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[future,function],type_ignores=[])),'<fin-state>','exec'),namespace)
    resolve=namespace['_fin_result_state']
    assert resolve(route='SQL',handoff=None,numeric_ok=False,citation_ok=True,no_evidence=False)['expression']=='cautious'
    assert resolve(route='SQL',handoff=None,numeric_ok=True,citation_ok=True,no_evidence=False)['expression']=='confident'
    assert resolve(route='SQL',handoff=None,numeric_ok=True,citation_ok=True,no_evidence=True)['expression']=='unable_to_find'


def test_smart_context_uses_named_short_company_and_selected_focus_without_cross_user_leakage():
    """Execute the real scope function without requiring external LLM/services.

    This is a behavioral regression, not a source-string assertion. The stub
    represents the already-authorized rows returned by _latest_document_records.
    """
    import ast
    import re
    from types import SimpleNamespace

    module = ast.parse(source('backend/app/services/orchestrator_service.py'))
    function = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == '_resolve_document_scope')
    # Deferred annotations let us execute the exact production function in an
    # isolated namespace, without importing Azure/SQL providers into this test.
    future = ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)
    code = compile(ast.fix_missing_locations(ast.Module(body=[future, function], type_ignores=[])), '<scope-regression>', 'exec')
    rows = [
        SimpleNamespace(document_uid='merc', company_name='Mercedes-Benz Group', filename='Mercedes_2025.pdf'),
        SimpleNamespace(document_uid='bmw', company_name='BMW AG', filename='BMW_2025.pdf'),
    ]
    namespace = {'re': re, '_latest_document_records': lambda user_sub, allow_all=False: rows}
    exec(code, namespace)
    resolve = namespace['_resolve_document_scope']
    assert resolve('Show BMW revenue', None, None, 'AUTO', 'user-A', focused_document_id='merc') == ['bmw']
    assert resolve('Explain its revenue', None, None, 'AUTO', 'user-A', focused_document_id='merc') == ['merc']
    assert resolve('Compare BMW with the active report', None, None, 'AUTO', 'user-A', focused_document_id='merc') == ['bmw', 'merc']
    assert resolve('Show reported revenue', None, None, 'AUTO', 'user-A') == []
    assert resolve('Show BMW revenue', None, None, 'AUTO', 'user-A', focused_document_id='unowned') == ['bmw']
    assert resolve('Show BMW revenue', 'merc', None, 'CURRENT', 'user-A') == ['merc']
