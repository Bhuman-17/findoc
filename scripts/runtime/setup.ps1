$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $Root

# OneDrive does not reliably support uv's hardlink cache mode on Windows.
# Copy mode prevents ERROR 396 / "cloud operation ... incompatible hardlinks".
$env:UV_LINK_MODE = 'copy'
$env:PYTHONUTF8 = '1'
$env:PGCLIENTENCODING = 'UTF8'
# Make backend/app importable for every root-level setup utility.
$env:PYTHONPATH = "$Root\backend"

. "$Root\scripts\runtime\postgres-local.ps1"

function Write-Step($Text) { Write-Host "`n==> $Text" -ForegroundColor Cyan }

function Assert-NativeSuccess([string]$Label) {
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE. Setup stopped so FinDoc is not launched in a half-installed state."
    }
}

Write-Host 'FinDoc Analyzer v6.5 - One-click Setup + Run' -ForegroundColor Green
Write-Host "Project: $Root"

Write-Step 'Checking PostgreSQL 16 / pgvector server'
Start-FinDocPostgres -Root $Root

Write-Step 'Checking uv / Python'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host 'uv not found. Installing with Python/pip ...'
    if (Get-Command py -ErrorAction SilentlyContinue) {
        py -m pip install uv
        Assert-NativeSuccess 'uv installation'
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        python -m pip install uv
        Assert-NativeSuccess 'uv installation'
    } else {
        throw 'Python is not installed or available on PATH.'
    }
}

# Python 3.13 is compatible with the selected dependency set and matches the user's Course 3 environment.
& uv python install 3.13
Assert-NativeSuccess 'Python 3.13 availability check'

$depsDir = "$Root\.findoc"
$depsMarker = "$depsDir\dependencies.ok"
$python = "$Root\backend\.venv\Scripts\python.exe"
$frontendModules = "$Root\frontend\node_modules"

if ((Test-Path $depsMarker) -and (Test-Path $python) -and (Test-Path $frontendModules)) {
    Write-Step 'Dependencies already prepared'
    Write-Host '[OK] Reusing the existing backend/frontend environment. Setup will rerun only database, validation and ingestion.' -ForegroundColor Green
} else {
    Write-Step 'Preparing backend environment'

    # Do not recursively delete a healthy .venv on Windows/OneDrive. PowerShell 5.1 can
    # fail mid-tree on long/deep package paths (for example LiteLLM guardrail YAML files),
    # leaving setup broken even though uv can repair the environment in place.
    $venvPath = "$Root\backend\.venv"
    $venvPython = "$venvPath\Scripts\python.exe"

    # A prior release forcibly terminated arbitrary listeners on 5173/8000/8010.
    # Do not kill unrelated user processes during dependency installation.
    Write-Host '[INFO] Existing applications listening on FinDoc ports are not terminated.'

    if ((Test-Path $venvPath) -and (Test-Path $venvPython)) {
        Write-Host '[OK] Existing backend virtual environment found. uv will synchronize/repair it in place.' -ForegroundColor Green
    } elseif (Test-Path $venvPath) {
        # The directory exists but is not a usable Python environment. Rename the root
        # directory instead of recursively deleting thousands of deep OneDrive paths.
        $staleVenv = "$Root\backend\.venv.stale.$(Get-Date -Format yyyyMMddHHmmss)"
        try {
            Move-Item -LiteralPath $venvPath -Destination $staleVenv -Force -ErrorAction Stop
            Write-Host "[WARN] Incomplete .venv moved to $(Split-Path -Leaf $staleVenv). A new environment will be created." -ForegroundColor DarkYellow
        } catch {
            Write-Host '[WARN] Could not rename the incomplete .venv. Falling back to long-path-safe Windows removal.' -ForegroundColor DarkYellow
            $fullVenvPath = [System.IO.Path]::GetFullPath($venvPath)
            $longVenvPath = "\\?\$fullVenvPath"
            & cmd.exe /d /c "rd /s /q `"$longVenvPath`""
            if (Test-Path $venvPath) {
                throw 'The old backend .venv is incomplete and could not be replaced. Close any Python/FinDoc terminals, pause OneDrive sync for this folder, then rerun SETUP_AND_RUN.bat.'
            }
        }
    }

    Write-Step 'Installing / synchronizing backend core + tests'
    & uv sync --project "$Root\backend" --extra dev --extra simfin --locked --link-mode copy
    Assert-NativeSuccess 'Backend dependency installation'

    # Active dependencies, including LlamaParse/MCP, come from uv.lock.
    # Optional Guardrails AI/RAGAS/Hugging Face adapter extras are not startup requirements.

    $python = "$Root\backend\.venv\Scripts\python.exe"
    if (-not (Test-Path $python)) { throw 'Backend Python environment was not created.' }

    Write-Step 'Installing React frontend dependencies'
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw 'Node.js/npm is required. Install Node.js LTS, then rerun SETUP_AND_RUN.bat.'
    }
    Push-Location "$Root\frontend"
    npm ci
    Assert-NativeSuccess 'Frontend dependency installation'
    Pop-Location

    New-Item -ItemType Directory -Path $depsDir -Force | Out-Null
    Set-Content -Path $depsMarker -Value "FinDoc dependencies prepared $(Get-Date -Format o)" -Encoding UTF8
    Write-Host '[OK] Dependency environment prepared. Future setup retries will not reinstall everything.' -ForegroundColor Green
}

# A v6.3 workspace can carry a valid dependencies.ok marker while having the
# older Langfuse SDK. Reconcile the v6.4 pin even on subsequent launches.
Write-Step 'Ensuring v6.5-compatible Langfuse SDK'
& uv pip install --python $python --link-mode copy 'langfuse==4.17.0'
Assert-NativeSuccess 'v6.5 Langfuse SDK installation'
# An upgrade may leave mixed/generated Langfuse submodules in the environment.
# Try the exact v4 import path and repair in place if import resolution is broken.
& $python -c "import langfuse; from langfuse import get_client; import importlib.metadata as md; assert md.version('langfuse') == '4.17.0'"
if ($LASTEXITCODE -ne 0) {
    Write-Host '[WARN] Langfuse v4 SDK import failed. Repairing package in-place...' -ForegroundColor DarkYellow
    & uv pip install --python $python --reinstall-package langfuse --link-mode copy 'langfuse==4.17.0'
    Assert-NativeSuccess 'Langfuse SDK clean reinstall'
    & $python -c "import langfuse; from langfuse import get_client; import importlib.metadata as md; assert md.version('langfuse') == '4.17.0'"
    Assert-NativeSuccess 'Langfuse v4 import verification'
}


Write-Step 'Ensuring PDF analysis export dependency' 
& uv pip install --python $python --link-mode copy 'reportlab>=4.2,<5'
Assert-NativeSuccess 'ReportLab PDF export dependency'


# Dependencies are installed above on first run. Avoid unnecessary npm sync on
# subsequent launches. The strict release gate performs the production build.
Write-Step 'Checking frontend installation'
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw 'Node.js/npm is required. Install Node.js LTS, then rerun SETUP_AND_RUN.bat.'
}
if (-not (Test-Path "$Root\frontend\node_modules")) {
    Push-Location "$Root\frontend"
    try {
        npm ci --no-audit --no-fund
        Assert-NativeSuccess 'Frontend dependency installation'
    } finally {
        Pop-Location
    }
} else {
    Write-Host '[OK] Frontend dependencies are installed. The v6.5 QA gate will run npm run build.' -ForegroundColor Green
}

Write-Step 'Reusing existing FinDoc configuration when available'
& $python "$Root\scripts\maintenance\import_existing_env.py"
Assert-NativeSuccess 'FinDoc configuration migration'
$dbName = (Get-FinDocEnvValue -Root $Root -Name 'DB_NAME' -Default 'findoc_db')
Write-Host "[OK] FinDoc application database target: $dbName" -ForegroundColor Green

Write-Step 'Checking Fin voice / ElevenLabs configuration'
$elevenEnabled = (Get-FinDocEnvValue -Root $Root -Name 'ELEVENLABS_ENABLED' -Default 'false').ToLower()
$elevenKey = Get-FinDocEnvValue -Root $Root -Name 'ELEVENLABS_API_KEY' -Default ''
$elevenVoice = Get-FinDocEnvValue -Root $Root -Name 'ELEVENLABS_VOICE_ID' -Default ''
$elevenAgent = Get-FinDocEnvValue -Root $Root -Name 'ELEVENLABS_AGENT_ID' -Default ''
$voiceReady = ($elevenEnabled -eq 'true') -and (-not [string]::IsNullOrWhiteSpace($elevenKey)) -and (-not [string]::IsNullOrWhiteSpace($elevenVoice)) -and (-not [string]::IsNullOrWhiteSpace($elevenAgent))

if ($voiceReady) {
    Write-Host '[OK] ElevenLabs Fin voice configuration found. Secret values were not printed.' -ForegroundColor Green
} elseif ($env:FINDOC_NONINTERACTIVE -eq '1') {
    Write-Host '[INFO] ElevenLabs is not fully configured; non-interactive setup will continue without voice.' -ForegroundColor Yellow
} else {
    Write-Host 'FinDoc v6.5 supports microphone dictation, spoken answers and Talk to Fin.' -ForegroundColor DarkCyan
    Write-Host 'Press ENTER to configure ElevenLabs now, or type N to skip voice for this run.' -ForegroundColor DarkGray
    $voiceChoice = Read-Host 'Configure Fin voice now? [Y/n]'
    if ($voiceChoice -notmatch '^[Nn]') {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Root\findoc.ps1" -Action VoiceConfig
        if ($LASTEXITCODE -ne 0) { throw 'ElevenLabs configuration failed.' }
        Write-Host '[OK] ElevenLabs Fin voice configuration saved.' -ForegroundColor Green
    } else {
        Write-Host '[INFO] Voice setup skipped. Text/RAG/SQL/MCP functionality will still run.' -ForegroundColor Yellow
    }
}

Write-Step 'Preparing dedicated UTF-8 FinDoc database'
& $python "$Root\scripts\maintenance\bootstrap.py" --prepare-only
Assert-NativeSuccess 'UTF-8 FinDoc database preparation'

Write-Step 'Validating integrations'
& $python "$Root\scripts\diagnostics\check_environment.py" --strict
Assert-NativeSuccess 'Integration validation'


# The v6.3 validator hard-codes version 6.3.0 and v6.3 source assertions;
# neither can correctly gate v6.5. They remain for historical investigation;
# the strict v6.5 gate runs after setup in SETUP_AND_RUN.bat.
Write-Step 'Preparing v6.5 release validation'
Write-Host '[INFO] v6.5 QA will check compilation, dependencies, acceptance, full unit/integration regressions, and React build before application launch.' -ForegroundColor Cyan

Write-Step 'Seeding Langfuse production prompts'
& $python "$Root\scripts\evaluation\seed_langfuse_prompts.py"
if ($LASTEXITCODE -ne 0) {
    Write-Host '[WARN] Langfuse prompt seeding was unavailable; versioned local prompts will remain active.' -ForegroundColor DarkYellow
}

Write-Step 'Seeding FinDoc Langfuse evaluation dataset'
& $python "$Root\scripts\evaluation\seed_langfuse_dataset.py"
if ($LASTEXITCODE -ne 0) {
    Write-Host '[WARN] Langfuse evaluation dataset could not be seeded; local evaluation still remains available.' -ForegroundColor DarkYellow
}

$demoBootstrap = (Get-FinDocEnvValue -Root $Root -Name 'BOOTSTRAP_DEMO_DATA' -Default 'false').ToLower() -eq 'true'
if ($demoBootstrap) {
    Write-Step 'Loading optional TechVision demo + LIVE LlamaParse + Azure pgvector indexing'
    $bootstrapOk = $true
    & $python "$Root\scripts\maintenance\bootstrap.py"
    if ($LASTEXITCODE -ne 0) {
        $bootstrapOk = $false
        Write-Host '[WARN] Optional demo ingestion/indexing did not complete. Core FinDoc setup is valid and the UI will still launch.' -ForegroundColor Yellow
    }

    Write-Step 'Building optional demo dashboards / normalized metrics'
    if ($bootstrapOk) {
        & $python "$Root\scripts\maintenance\backfill_structured.py"
        if ($LASTEXITCODE -ne 0) {
            Write-Host '[WARN] Optional demo dashboard backfill did not fully complete. FinDoc will still start.' -ForegroundColor Yellow
        }
    }
} else {
    Write-Step 'Skipping optional bundled demo ingestion for fast startup'
    Write-Host '[OK] Core database + integrations are ready. FinDoc will launch now; upload your own reports from the UI.' -ForegroundColor Green
    Write-Host '[INFO] To preload the bundled TechVision demo later, run .\findoc.ps1 DemoBootstrap.' -ForegroundColor DarkCyan
}

Write-Host "`n[OK] Core setup completed. Strict v6.5 QA must still pass before launching." -ForegroundColor Green
Write-Host 'Returning to OneClick launcher for strict v6.5 QA.' -ForegroundColor Green
