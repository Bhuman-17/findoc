"""Strict v6.5 setup quality gate. Offline tests are not browser/live-provider E2E.

Run automatically from SETUP_AND_RUN.bat after scripts/runtime/setup.ps1, or independently with
.\findoc.ps1 QA. Reports always go to .findoc/qa (excluded from distribution).
The setup guard intentionally blocks launch on *any* mandatory test failure.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# Direct PowerShell invocation must also print Vite/pytest Unicode safely.
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / '.findoc' / 'qa'

# Generated outputs are local. Still redact standard key/token formats from logs.
REDACTIONS = [
    (re.compile(r'(?i)((?:api[_-]?key|secret|password|authorization|bearer|token)\s*[:=]\s*)([^\s,;]+)'), r'\1[REDACTED]'),
    (re.compile(r'\bsk[_-][a-zA-Z0-9_-]{16,}\b'), '[REDACTED_KEY]'),
    (re.compile(r'\bpk[_-][a-zA-Z0-9_-]{24,}\b'), '[REDACTED_KEY]'),
]


def redact(value: str) -> str:
    for pattern, repl in REDACTIONS:
        value = pattern.sub(repl, value)
    return value


def available_python() -> str:
    venv = ROOT / 'backend' / '.venv' / 'Scripts' / 'python.exe'
    # Windows gets its own project environment; Linux is only for internal QA.
    return str(venv) if venv.exists() else sys.executable


def required_checks() -> list[tuple[str, list[str], Path, int]]:
    py = available_python()
    npm = ('npm.cmd' if os.name == 'nt' else 'npm')
    env = ROOT
    return [
        ('Python compilation', [py, '-m', 'compileall', '-q', 'backend/app', 'scripts', 'mcp-server'], env, 120),
        ('Dependency imports and configuration diagnostics', [py, 'scripts/diagnostics/check_v64_runtime.py'], env, 180),
        ('v6.5 SQLAlchemy SQLite action and financial truth integration', [py, 'scripts/tests/v65_sqlite_smoke.py'], env, 180),
        ('v6.5 HTTP API action and authorization smoke (stubbed auth, SQLite)', [py, 'scripts/tests/v65_http_smoke.py'], env, 180),
        ('v6.5 Fin Action Planner regression', ['node', 'frontend/src/fin/runTests.mjs'], env, 60),
        ('Quality-gate self tests', [py, '-m', 'unittest', 'discover', '-s', 'scripts/tests', '-v'], env, 180),
        ('Historical v6.4 acceptance regressions', [py, '-m', 'pytest', 'backend/tests/unit/test_v64_acceptance.py', '-q'], env, 300),
        ('Full backend unit regression', [py, '-m', 'pytest', 'backend/tests/unit', '-q'], env, 900),
        ('Backend ASGI integration smoke', [py, '-m', 'pytest', 'backend/tests/integration', '-q'], env, 300),
        ('React production build', [npm, 'run', 'build'], ROOT / 'frontend', 900),
    ]


def execute(command: list[str], cwd: Path, timeout: int) -> tuple[int, str, float]:
    start = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
            env={**os.environ, 'PYTHONPATH': str(ROOT / 'backend'), 'PYTHONUTF8': '1', 'FINDOC_TELEMETRY_DISABLED': '1', 'FINDOC_CLOUD_IO_DISABLED': '1'},
            check=False,
        )
        return proc.returncode, redact(proc.stdout or ''), round(time.monotonic() - start, 2)
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or b''
        if isinstance(output, bytes):
            output = output.decode('utf-8', errors='replace')
        return 124, redact(output + f'\n[ERROR] Timed out after {timeout} seconds.'), round(time.monotonic() - start, 2)
    except OSError as exc:
        return 127, f'[ERROR] Unable to launch command: {type(exc).__name__}: {exc}', round(time.monotonic() - start, 2)


def report_markdown(data: dict) -> str:
    def cell(s: object) -> str:
        return str(s).replace('|', '\\|').replace('\n', ' ')
    lines = [
        '# FinDoc Enterprise v6.5 OneClick — Quality Gate',
        '',
        f"**Overall: {data['overall']}** — {data['created_at']}",
        '',
        'The launcher runs setup first, then blocks automatic launch if **any mandatory check fails**.',
        '',
        '| Check | Class | Result | Seconds |',
        '|---|---|---|---:|',
    ]
    for check in data['checks']:
        lines.append(f"| {cell(check['name'])} | {cell(check['classification'])} | {cell(check['status'])} | {cell(check.get('seconds','—'))} |")
    lines.extend(['', '## Scope and limitations',
        '',
        '- **Unit and ASGI integration tests** run locally, but do not prove a production service, PostgreSQL bootstrap or real upload pipeline.',
        '- **Frontend build** compiles Vite/React but does not execute a real browser.',
        '- **External integrations** (ElevenLabs STT/TTS, Langfuse prompt/dataset/trace APIs, SEC/FX/Alpha Vantage) are NOT TESTED here.',
        '- **Browser E2E** (upload, persistent global Fin, charts, voice, citations, Auth0 roles, page switching) is NOT TESTED here.',
        '- **Live post-launch runtime** is NOT TESTED by this prelaunch gate. findoc.ps1 Run checks service availability after launch.',
        '- Historical regressions remain mandatory. historical contracts are preserved to check Smart Context and selective Human Review behavior; any new failure still blocks launch.',
        '',
        '## Detailed local logs', '',
    ])
    for check in data['checks']:
        if check.get('log'):
            lines.append(f"- **{check['name']}**: `{check['log']}` (exit {check.get('exit_code')})")
    lines.extend(['', 'Use `.\\findoc.ps1 QA` to repeat the gate. Use `.\\findoc.ps1 Run` to start separately for **development only** if the gate is blocked.',
                  '', 'Manual test guidance: `docs/13_Demo_Script.md`.', ''])
    return '\n'.join(lines)


def write_report(data: dict) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / 'LATEST_REPORT.json').write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (REPORT_DIR / 'LATEST_REPORT.md').write_text(report_markdown(data), encoding='utf-8')


def run(setup_failed: bool = False) -> int:
    checks: list[dict] = []
    report: dict = {
        'project': 'FinDoc Enterprise v6.5.0',
        'created_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'overall': 'NOT RUN',
        'checks': checks,
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    if setup_failed:
        checks.append({'name': 'Environment/dependency/database setup', 'classification': 'MANDATORY',
                       'status': 'FAILED', 'note': 'setup.ps1 exited nonzero; no QA tests were attempted.'})
        report['overall'] = 'BLOCKED: SETUP FAILED'
        write_report(report)
        print(f'\n[BLOCKED] Setup failed. Validation report: {REPORT_DIR / "LATEST_REPORT.md"}', flush=True)
        return 1
    print('FinDoc Enterprise v6.5 mandatory quality gate', flush=True)
    mandatory = required_checks()
    for idx, (name, command, cwd, timeout) in enumerate(mandatory, 1):
        safe_name = f'{idx:02d}_{re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")}'
        logfile = f'{safe_name}.log'
        print(f'\n[{idx}/{len(mandatory)}] {name} ...', flush=True)
        code, output, seconds = execute(command, cwd, timeout)
        (REPORT_DIR / logfile).write_text(output + '\n', encoding='utf-8')
        status = 'PASS' if code == 0 else 'FAIL'
        checks.append({'name': name, 'classification': 'MANDATORY', 'status': status,
                       'exit_code': code, 'seconds': seconds, 'log': logfile})
        lines = output.strip().splitlines()
        if lines:
            if len(lines) > 24:
                print(f'  (showing final 24 of {len(lines)} log lines)')
            for line in lines[-24:]:
                print('  ' + line, flush=True)
        print(f'[{status}] {name} ({seconds}s)', flush=True)
        report['overall'] = 'INCOMPLETE'
        write_report(report)

    # The following checks are intentionally not pretended to have been run.
    for name in ('Real Langfuse/ElevenLabs/market-provider functional checks',
                 'Browser E2E (voice, ingestion, Finance, charts and UI actions)',
                 'Windows post-launch runtime and database smoke'):
        checks.append({'name': name, 'classification': 'MANUAL / SEPARATE',
                       'status': 'NOT TESTED'})
    failures = [x for x in checks if x['classification'] == 'MANDATORY' and x['status'] != 'PASS']
    report['overall'] = ('BLOCKED: ' + str(len(failures)) + ' MANDATORY CHECK(S) FAILED') if failures else 'PRELAUNCH GATE PASSED — LIVE E2E NOT TESTED'
    write_report(report)
    print('\n' + '=' * 72)
    print(report['overall'])
    print('Report: ' + str(REPORT_DIR / 'LATEST_REPORT.md'))
    print('Runtime / external-provider / browser E2E are NOT included in a prelaunch pass.')
    return 1 if failures else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--setup-failed', action='store_true', help='Record setup failure without trying any tests')
    opts = parser.parse_args()
    raise SystemExit(run(setup_failed=opts.setup_failed))
