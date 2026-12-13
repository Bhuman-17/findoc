from __future__ import annotations

import argparse
import compileall
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PASS = 0
FAIL = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"[OK] {label}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"[FAIL] {label}" + (f" — {detail}" if detail else ""))


def text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8", errors="ignore")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", action="store_true", help="Validate an installed local workspace where .env may legitimately exist")
    args = parser.parse_args()

    mode = "runtime" if args.runtime else "release"
    print(f"FinDoc Analyzer Enterprise v6.3 {mode}-contract validation\n")

    compile_ok = compileall.compile_dir(str(ROOT / "backend" / "app"), quiet=1)
    compile_ok = compileall.compile_dir(str(ROOT / "scripts"), quiet=1) and compile_ok
    compile_ok = compileall.compile_dir(str(ROOT / "mcp-server"), quiet=1) and compile_ok
    check("Python source compiles", compile_ok)

    package = json.loads(text("frontend/package.json"))
    check("Frontend version is 6.3.0", package.get("version") == "6.3.0")
    check("ElevenLabs React SDK is declared", "@elevenlabs/react" in package.get("dependencies", {}))

    settings = text("backend/app/core/settings.py")
    for key in ("elevenlabs_enabled", "elevenlabs_api_key", "elevenlabs_voice_id", "elevenlabs_agent_id"):
        check(f"Backend setting: {key}", key in settings)

    routes = text("backend/app/api/routes.py")
    for endpoint in ("/voice/status", "/voice/scribe-token", "/voice/session", "/voice/speak"):
        check(f"Voice endpoint {endpoint}", endpoint in routes)
    check("Query stream emits real runtime progress", "progress=progress" in routes and "asyncio.Queue" in routes)

    app = text("frontend/src/app/WorkspaceApp.jsx")
    check("Persistent Talk to Fin UI", "Talk to Fin" in app and "toggleTalkMode" in app)
    check("Mic dictation UI", "toggleDictation" in app and "MicOff" in app)
    check("Light/dark/system theme control", "themePreference" in app and "cycleTheme" in app)
    check("Voice result auto-speech", "p.spoken_answer || p.answer" in app)

    voice = text("frontend/src/voice/useFinVoice.js")
    check("Scribe VAD hands-free commit", "CommitStrategy.VAD" in voice)
    check("Scribe single-use-token client path", "getScribeToken" in voice)
    check("TTS output drives audio analyser", "createAnalyser" in voice and "setAudioLevel" in voice)

    mascot = text("frontend/src/mascot/FinMascot3D.jsx")
    moods = text("frontend/src/mascot/finMood.js")
    check("Fin mouth audio sync", "audioLevel" in mascot and "mood === 'speaking'" in mascot)
    for state in ("listening", "thinking", "searching", "calculating", "verifying", "speaking", "confident", "unable_to_find", "alarmed"):
        check(f"Fin state: {state}", state in moods and state in mascot)

    finance = text("backend/app/services/document_financial_service.py")
    check("Reported metrics outrank derived proxies", "prior.is_derived and not r.is_derived" in finance)
    check("R&D percentage-of-revenue request is resolved", "R&D Intensity" in finance and "percentage of revenue" in finance)

    handoff = text("backend/app/services/handoff_service.py")
    check("Normal RAG answers are not auto-escalated for no evidence", 'no_evidence and route in {"SQL", "HYBRID"}' in handoff)
    check("Review requires material verification/conflict triggers", "conflicting_evidence" in handoff and "numeric_verified" in handoff)

    mcp = text("backend/app/services/mcp_service.py")
    check("Gold has deterministic INR/10g conversion", "31.1034768" in mcp and "INR/10g" in mcp)
    tool_kind = mcp[mcp.find("def _tool_kind"):mcp.find("async def _get")]
    check("Gold remains separate from FX route", 'return "gold"' in tool_kind and 'return "fx"' in tool_kind and tool_kind.find('return "gold"') < tool_kind.find('currency_hits ='))

    ingestion = text("backend/app/services/ingestion_service.py")
    llm = text("backend/app/services/llm_service.py")
    check("Multimodal structured JSON extraction", "analyze_financial_image" in ingestion and "image_structured_extraction" in llm)
    check("Multimodal independent validation", "image_structured_validation" in llm and "visual_validation" in ingestion)

    prompts = text("backend/app/services/prompts.py")
    prompt_names = re.findall(r'"(findoc-[a-z0-9-]+)"\s*:', prompts)
    check("Hardened prompt library >= 16 contracts", len(set(prompt_names)) >= 16, f"{len(set(prompt_names))} prompt contracts")
    for name in ("findoc-metric-resolver", "findoc-multimodal-extractor", "findoc-numeric-validator", "findoc-out-of-scope-response", "findoc-voice-response-compressor"):
        check(f"Prompt contract {name}", name in prompts)

    dataset_path = ROOT / "evaluation" / "datasets" / "findoc_master_eval_v63.json"
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))
    categories = Counter(c.get("category") for c in cases)
    check("Master evaluation dataset has 180 cases", len(cases) == 180, f"{len(cases)} cases")
    expected_categories = {"routing", "document_rag", "structured_metrics", "calculations", "comparison", "research", "multimodal", "live_mcp", "gold_fx", "sec", "out_of_scope", "conversation_context", "citations", "handoff", "prompt_injection", "voice"}
    check("Master evaluation covers every v6.3 capability", expected_categories.issubset(categories), ", ".join(sorted(categories)))
    questions = "\n".join(str(c.get("question", "")) for c in cases).lower()
    for phrase in ("gold", "r&d", "free cash flow", "cake", "voice"):
        check(f"Regression coverage includes {phrase}", phrase in questions)

    env_example = text(".env.example")
    check("ElevenLabs env placeholders are present", all(x in env_example for x in ("ELEVENLABS_API_KEY=", "ELEVENLABS_VOICE_ID=", "ELEVENLABS_AGENT_ID=")))
    if args.runtime:
        check("Local runtime .env is allowed and remains gitignored", ".env" in text(".gitignore"))
    else:
        check("No root .env is packaged", not (ROOT / ".env").exists())

    # Scan source/config/docs for high-entropy API keys. This intentionally excludes
    # generated caches and virtual environments. A release zip must never contain the
    # credential supplied during development.
    secret_re = re.compile(r"\bsk[_-][A-Za-z0-9_-]{28,}\b")
    hits: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(part in {".venv", "node_modules", "__pycache__", ".pytest_cache"} for part in path.parts):
            continue
        if args.runtime and (path.name == ".env" or ".findoc" in path.parts):
            # Runtime workspaces legitimately contain local secrets/backups. They are
            # excluded from source scanning and remain protected by .gitignore.
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".pdf", ".zip", ".xlsx", ".docx", ".pptx"}:
            continue
        try:
            value = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if secret_re.search(value):
            hits.append(str(path.relative_to(ROOT)))
    check("Release contains no API-key-shaped secrets", not hits, ", ".join(hits[:5]))

    print(f"\nResult: {PASS} passed, {FAIL} failed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
