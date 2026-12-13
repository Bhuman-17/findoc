from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8", errors="ignore")


def test_v63_voice_credentials_are_backend_only_placeholders():
    settings = read("backend/app/core/settings.py")
    env = read(".env.example")
    ui = read("frontend/src/voice/useFinVoice.js")
    assert "elevenlabs_api_key" in settings
    assert "ELEVENLABS_API_KEY=" in env
    assert "ELEVENLABS_VOICE_ID=" in env
    assert "ELEVENLABS_AGENT_ID=" in env
    assert "ELEVENLABS_API_KEY" not in ui
    assert ".env" in read(".gitignore")


def test_v63_voice_api_and_secure_scribe_contract():
    routes = read("backend/app/api/routes.py")
    service = read("backend/app/services/elevenlabs_service.py")
    for endpoint in ("/voice/status", "/voice/scribe-token", "/voice/session", "/voice/speak"):
        assert endpoint in routes
    assert "single-use-token/realtime_scribe" in service
    assert "convai/conversation/get-signed-url" in service
    assert '"xi-api-key"' in service


def test_v63_voice_keeps_findoc_as_reasoning_brain():
    app = read("frontend/src/app/WorkspaceApp.jsx") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    voice = read("frontend/src/voice/useFinVoice.js")
    provider = read("frontend/src/fin/FinProvider.jsx")
    entrypoint = read("frontend/src/main.jsx")
    assert 'sendRef.current?.(text.trim())' in provider
    assert 'sendRef.current = send' in app
    assert '<FinProvider>' in entrypoint
    assert "p.spoken_answer || p.answer" in app
    assert "streamQuery" not in voice  # voice hook only handles ears/voice
    assert "getScribeToken" in voice and "synthesizeSpeech" in voice


def test_v63_fin_state_machine_and_audio_sync():
    mood = read("frontend/src/mascot/finMood.js")
    mascot = read("frontend/src/mascot/FinMascot3D.jsx")
    app = read("frontend/src/app/WorkspaceApp.jsx") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    for state in (
        "listening", "hearing", "thinking", "searching", "reading", "calculating",
        "focused", "verifying", "speaking", "skeptical", "cautious", "confused",
        "unable_to_find", "alarmed", "happy", "confident",
    ):
        assert state in mood
    assert "audioLevel" in mascot
    assert "createAnalyser" in read("frontend/src/voice/useFinVoice.js")
    assert "moodForStage(event.stage)" in app
    assert "moodForResult(p)" in app


def test_v63_gold_is_not_misrouted_to_fx():
    mcp = read("backend/app/services/mcp_service.py")
    start = mcp.index("def _tool_kind")
    end = mcp.find("\n    async def ", start)
    fn = mcp[start:end if end > start else None]
    assert fn.index('return "gold"') < fn.index("currency_hits =")
    assert "31.1034768" in mcp
    assert "INR/10g" in mcp


def test_v63_metric_authority_and_selective_review():
    finance = read("backend/app/services/document_financial_service.py")
    handoff = read("backend/app/services/handoff_service.py")
    assert "prior.is_derived and not r.is_derived" in finance
    assert "R&D Intensity" in finance
    assert "conflicting_evidence" in handoff
    assert "numeric_verified" in handoff
    # v6.4 migration: ordinary no-evidence answers no longer trigger review.
    assert 'if conflicting_evidence:' in handoff
    assert 'not numeric_verified and route in {"SQL", "HYBRID"} and not no_evidence' not in handoff
    assert 'if confidence < settings.handoff_confidence_threshold' not in handoff


def test_v63_multimodal_is_structured_then_validated():
    llm = read("backend/app/services/llm_service.py")
    ingestion = read("backend/app/services/ingestion_service.py")
    assert "analyze_financial_image" in llm
    assert "image_structured_extraction" in llm
    assert "image_structured_validation" in llm
    assert "visual_validation" in ingestion
    for field in ("currency", "unit", "periods", "kpis", "tables", "segments", "risks", "unreadable"):
        assert field in llm


def test_v63_prompt_library_is_specialized():
    prompts = read("backend/app/services/prompts.py")
    names = set(re.findall(r'"(findoc-[a-z0-9-]+)"\s*:', prompts))
    assert len(names) >= 16
    required = {
        "findoc-metric-resolver", "findoc-multimodal-extractor", "findoc-multimodal-validator",
        "findoc-live-finance-synthesis", "findoc-citation-validator", "findoc-numeric-validator",
        "findoc-out-of-scope-response", "findoc-fin-expression", "findoc-voice-response-compressor",
    }
    assert required <= names


def test_v63_master_evaluation_dataset_has_full_coverage():
    cases = json.loads(read("evaluation/datasets/findoc_master_eval_v63.json"))
    assert len(cases) == 180
    categories = Counter(c.get("category") for c in cases)
    expected = {
        "routing", "document_rag", "structured_metrics", "calculations", "comparison", "research",
        "multimodal", "live_mcp", "gold_fx", "sec", "out_of_scope", "conversation_context",
        "citations", "handoff", "prompt_injection", "voice",
    }
    assert expected <= set(categories)
    corpus = "\n".join(str(c.get("question", "")) for c in cases).lower()
    for phrase in ("gold", "r&d", "free cash flow", "cake", "voice"):
        assert phrase in corpus


def test_v63_theme_and_global_ask_contract():
    app = read("frontend/src/app/WorkspaceApp.jsx") + (Path(__file__).resolve().parents[3] / 'frontend/src/features/chat/createChatSubmission.js').read_text(encoding='utf-8')
    css = read("frontend/src/app/styles/theme-voice.css")
    assert "themePreference" in app and "cycleTheme" in app
    assert "Talk to Fin" in app and "Ask FinDoc" in app
    assert "import FinDock from '../fin/FinDock'" in app
    assert '<FinDock ' in app
    assert 'fin-sidecar' in read("frontend/src/fin/FinDock.jsx")
    assert '[data-theme="light"]' in css
    assert '[data-theme="dark"]' in css


def test_v64_setup_and_run_has_strict_prelaunch_gate():
    # v6.4 migration: v6.3's hard-coded release validator and build-in-setup
    # were intentionally superseded by an explicit mandatory gate.
    bat = read("SETUP_AND_RUN.bat")
    setup = read("scripts/runtime/setup.ps1")
    commands = read("findoc.ps1")
    gate = read("scripts/oneclick_qa.py")
    importer = read("scripts/maintenance/import_existing_env.py")
    assert "findoc.ps1" in bat and "SetupAndRun" in bat
    block = commands[commands.index("'SetupAndRun' {"):commands.index("'Setup' {")]
    assert block.index("setup.ps1") < block.index("oneclick_qa.py") < block.index("Start-FinDoc")
    assert "Invoke-CheckedPython" in block and "if ($LASTEXITCODE -ne 0)" in commands
    assert "if errorlevel 1" in bat
    assert "-Action VoiceConfig" in setup  # compatibility tool
    assert "validate_v63.py" not in setup
    assert "Full backend unit regression" in gate
    assert "React production build" in gate and "'run', 'build'" in gate
    assert "ElevenLabs" in gate and "NOT TESTED" in gate
    assert "ELEVENLABS_API_KEY" in importer and "ELEVENLABS_AGENT_ID" in importer
