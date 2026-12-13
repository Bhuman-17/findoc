[CmdletBinding()]
param(
    [Parameter(Position=0)]
    [ValidateSet('Help','SetupAndRun','Setup','Run','Stop','QA','Evaluate','Backend','Frontend','MCP','MCPProtocol','RuntimeCheck','GoldCheck','Graph','VoiceConfig','DemoBootstrap','Worker')]
    [string]$Action = 'Help',
    [switch]$NoBrowser
)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
Set-Location $Root
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = Join-Path $Root 'backend'
$python = Join-Path $Root 'backend/.venv/Scripts/python.exe'

function Invoke-CheckedPython([string[]]$Arguments) {
    if (-not (Test-Path -LiteralPath $python)) { throw 'Run SETUP_AND_RUN.bat to prepare the backend environment.' }
    & $python @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python command failed (exit $LASTEXITCODE)." }
}

function Start-FinDoc {
$ErrorActionPreference = 'Stop'

Set-Location $Root
$env:UV_LINK_MODE = 'copy'
$env:PYTHONUTF8 = '1'
$env:PGCLIENTENCODING = 'UTF8'

. "$Root\scripts\runtime\postgres-local.ps1"

function Start-Terminal($Title, $Command) {
    $logName = $Title.ToLower().Replace(' ', '-')
    $logDir = Join-Path $Root 'logs'
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    Start-Process powershell.exe -WindowStyle Hidden -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-Command',$Command -RedirectStandardOutput (Join-Path $logDir "$logName.out.log") -RedirectStandardError (Join-Path $logDir "$logName.err.log") | Out-Null
}

function Assert-FinDocPortFree([int]$Port) {
    $listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -gt 0) {
        throw "Port $Port is already in use. Stop existing FinDoc with  .\findoc.ps1 Stop or close the process owning this port. FinDoc will never kill unrelated services."
    }
}

function Get-BackendHealth {
    try {
        return Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -Method Get -TimeoutSec 3
    } catch { return $null }
}

Write-Host 'Starting FinDoc Analyzer...' -ForegroundColor Green
Start-FinDocPostgres -Root $Root

$python = "$Root\backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python) -or -not (Test-Path "$Root\frontend\node_modules")) {
    Write-Host 'One-time environment is incomplete. Running setup first...' -ForegroundColor Yellow
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Root\scripts\runtime\setup.ps1"
    if ($LASTEXITCODE -ne 0) { throw 'FinDoc setup failed.' }
}
$python = "$Root\backend\.venv\Scripts\python.exe"

# Previous failed attempts can leave Vite/Uvicorn listening on the same ports.
# Refuse occupied ports; never terminate unrelated services.
foreach ($port in @(5173, 8000, 8010)) { Assert-FinDocPortFree $port }
Start-Sleep -Seconds 1

# Start all three processes immediately.  MCP and FastAPI are launched first so the
# browser is less likely to render before its APIs exist, but we do not wait for any
# optional RAG/demo ingestion before showing the UI.
Start-Terminal 'FinDoc MCP Gateway' "Set-Location '$Root'; &'$python' -m uvicorn --app-dir '$Root\mcp-server' server:app --host 127.0.0.1 --port 8010"
$env:BOARD_EXECUTION_MODE = 'external'
Start-Terminal 'FinDoc Board Worker' "Set-Location '$Root'; &'$python' -m app.investment.worker --workspace-root '$Root'"
Start-Terminal 'FinDoc Backend' "Set-Location '$Root'; `$env:PYTHONUTF8='1'; `$env:PGCLIENTENCODING='UTF8'; &'$python' -m uvicorn app.main:app --app-dir '$Root\backend' --host 127.0.0.1 --port 8000"
Start-Terminal 'FinDoc Frontend' "Set-Location '$Root\frontend'; npm run dev -- --host 127.0.0.1"

Write-Host 'Waiting for FinDoc frontend...' -ForegroundColor Cyan
for ($i=0; $i -lt 45; $i++) {
    if (Test-FinDocPort 5173) { break }
    Start-Sleep -Milliseconds 500
}
if (Test-FinDocPort 5173) {
    Write-Host '[OK] Frontend online: http://localhost:5173' -ForegroundColor Green
    if (-not $NoBrowser) { Start-Process 'http://localhost:5173' }
} else {
    Write-Host '[ERROR] Frontend did not start on port 5173. Read logs/findoc-frontend.err.log.' -ForegroundColor Red
}

Write-Host 'Waiting for Financial MCP gateway + live FX tool...' -ForegroundColor Cyan
$mcpReady = $false
for ($i=0; $i -lt 40; $i++) {
    try {
        $mh = Invoke-RestMethod -Uri 'http://127.0.0.1:8010/health' -Method Get -TimeoutSec 2
        if ($mh.status -eq 'ok') { $mcpReady = $true; break }
    } catch {}
    Start-Sleep -Milliseconds 500
}
if ($mcpReady) {
    try {
        $fx = Invoke-RestMethod -Uri 'http://127.0.0.1:8010/tools/fx?base=INR&quote=EUR' -Method Get -TimeoutSec 12
        if ($fx.rate) {
            Write-Host "[OK] MCP live FX smoke test passed ($($fx.provider))." -ForegroundColor Green
        } else {
            Write-Host '[WARN] MCP gateway is online but the live FX provider returned no rate.' -ForegroundColor DarkYellow
        }
    } catch {
        Write-Host "[WARN] MCP gateway is online, but live FX test failed: $($_.Exception.Message)" -ForegroundColor DarkYellow
    }
} else {
    Write-Host '[WARN] MCP gateway did not become ready on port 8010. FinDoc document analysis can still start.' -ForegroundColor DarkYellow
}

Write-Host 'Waiting for FastAPI backend...' -ForegroundColor Cyan
$health = $null
for ($i=0; $i -lt 90; $i++) {
    $health = Get-BackendHealth
    if ($health) { break }
    Start-Sleep -Seconds 1
}

if (-not $health) {
    Write-Host '[ERROR] FastAPI did not become reachable on port 8000. The frontend remains open and will keep retrying automatically.' -ForegroundColor Red
    Write-Host 'Read logs/findoc-backend.err.log for the exact backend error.' -ForegroundColor Yellow
    exit 1
}

if ($health.ready -eq $true) {
    Write-Host "[OK] Backend core ready: DB=$($health.database) pgvector=$($health.pgvector) appTables=$($health.app_tables)" -ForegroundColor Green
    if ($health.auth0_active -eq $true) {
        Write-Host '[OK] Authentication: Auth0 active' -ForegroundColor Green
    } else {
        Write-Host "[INFO] Authentication mode: $($health.auth_mode). If a valid VITE_AUTH0_CLIENT_ID exists, rerun setup to auto-enable Auth0." -ForegroundColor Yellow
    }
    if ($health.rag_ready -eq $true) {
        Write-Host "[OK] RAG ready: LlamaParse=$($health.llamaparse) vectors=$($health.vector_rows)" -ForegroundColor Green
    } elseif ($health.llamaparse_configured -eq $true) {
        Write-Host '[INFO] LlamaParse is configured; upload/index a report to activate the document RAG indicator.' -ForegroundColor Yellow
    } else {
        Write-Host '[WARN] LlamaParse credentials are not configured.' -ForegroundColor DarkYellow
    }
} else {
    Write-Host '[WARN] FastAPI is reachable but reports degraded core readiness. The browser will keep retrying automatically.' -ForegroundColor Yellow
    $health | ConvertTo-Json -Depth 5 | Write-Host
}

Write-Host '[OK] FinDoc launch sequence complete.' -ForegroundColor Green
Write-Host 'FinDoc UI:       http://localhost:5173' -ForegroundColor Green
Write-Host 'FastAPI Swagger: http://127.0.0.1:8000/docs' -ForegroundColor Green
Write-Host 'Health:          http://127.0.0.1:8000/api/health' -ForegroundColor Green
Write-Host 'MCP Gateway:     http://127.0.0.1:8010/health' -ForegroundColor Green

}

function Stop-FinDoc {
$ErrorActionPreference = 'Continue'
$stopped = 0
foreach ($port in 5173,8000,8010) {
    $connections = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
    foreach ($c in $connections) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)" -ErrorAction SilentlyContinue
        $cmd = [string]$proc.CommandLine
        $isFinDoc = ($cmd -like "*$Root*") -and (($cmd -like '*uvicorn*') -or ($cmd -like '*vite*'))
        if ($isFinDoc) {
            Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
            $stopped++
        } else {
            Write-Warning "Port $port belongs to an unrecognized process. Not terminating it."
        }
    }
}
Get-CimInstance Win32_Process -Filter "name='python.exe'" -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -like "*$Root*" -and $_.CommandLine -like '*-m app.investment.worker*' -and $_.CommandLine -like '*--workspace-root*'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $stopped++ }
Write-Host "Stopped $stopped FinDoc-owned process(es); PostgreSQL left running." -ForegroundColor Green
}

function Set-FinDocVoice {
$ErrorActionPreference = 'Stop'
Set-Location $Root
$EnvPath = Join-Path $Root '.env'

function Upsert-Env([string]$Name, [string]$Value) {
    if (-not (Test-Path $EnvPath)) {
        if (Test-Path (Join-Path $Root '.env.example')) { Copy-Item (Join-Path $Root '.env.example') $EnvPath }
        else { New-Item -ItemType File -Path $EnvPath | Out-Null }
    }
    $lines = @(Get-Content $EnvPath -ErrorAction SilentlyContinue)
    $pattern = '^' + [regex]::Escape($Name) + '='
    $found = $false
    $updated = foreach ($line in $lines) {
        if ($line -match $pattern) { $found = $true; "$Name=$Value" } else { $line }
    }
    if (-not $found) { $updated += "$Name=$Value" }
    Set-Content -Path $EnvPath -Value $updated -Encoding UTF8
}

Write-Host 'FinDoc v6.3 - ElevenLabs secure local configuration' -ForegroundColor Cyan
Write-Host 'The API key is stored only in your local .env and is never written into the release package.' -ForegroundColor DarkGray
$secure = Read-Host 'ElevenLabs API key' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try { $apiKey = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
$voiceId = Read-Host 'ElevenLabs Voice ID'
$agentId = Read-Host 'ElevenLabs Agent ID'

if ([string]::IsNullOrWhiteSpace($apiKey)) { throw 'API key cannot be empty.' }
if ([string]::IsNullOrWhiteSpace($voiceId)) { throw 'Voice ID cannot be empty.' }
if ([string]::IsNullOrWhiteSpace($agentId)) { throw 'Agent ID cannot be empty.' }

Upsert-Env 'ELEVENLABS_ENABLED' 'true'
Upsert-Env 'ELEVENLABS_API_KEY' $apiKey.Trim()
Upsert-Env 'ELEVENLABS_VOICE_ID' $voiceId.Trim()
Upsert-Env 'ELEVENLABS_AGENT_ID' $agentId.Trim()
Upsert-Env 'ELEVENLABS_TTS_MODEL' 'eleven_multilingual_v2'
Upsert-Env 'ELEVENLABS_TTS_OUTPUT_FORMAT' 'mp3_44100_128'
Upsert-Env 'ELEVENLABS_STT_MODEL' 'scribe_v2_realtime'
Write-Host '[OK] ElevenLabs settings saved to local .env.' -ForegroundColor Green
Write-Host 'Voice configuration is ready. SETUP_AND_RUN.bat will validate and start FinDoc.' -ForegroundColor Green
}

try {
    switch ($Action) {
        'Help' {
            Write-Host 'FinDoc PowerShell commands (run from the project root):'
            Write-Host '  .\findoc.ps1 SetupAndRun   Setup -> mandatory QA -> start services'
            Write-Host '  .\findoc.ps1 Run           Start existing installation; Swagger /docs'
            Write-Host '  .\findoc.ps1 Stop          Stop this workspace services; retain PostgreSQL'
            Write-Host '  .\findoc.ps1 QA            Repeat all ten offline quality gate stages'
            Write-Host '  .\findoc.ps1 Evaluate      Model/provider evaluation; uses configured services'
            Write-Host '  .\findoc.ps1 Backend       Foreground API and graph logs in VS Code'
            Write-Host '  .\findoc.ps1 Worker        Foreground durable LangGraph worker and logs'
            Write-Host '  .\findoc.ps1 Frontend      Foreground Vite (separate terminal)'
            Write-Host '  .\findoc.ps1 MCP           Foreground financial MCP gateway'
            Write-Host '  .\findoc.ps1 MCPProtocol   Standards-based MCP protocol server'
            Write-Host '  .\findoc.ps1 RuntimeCheck  Existing runtime health checks'
            Write-Host '  .\findoc.ps1 GoldCheck     Existing gold-provider checks'
            Write-Host '  .\findoc.ps1 Graph         Print compiled Mermaid graph; no model request'
            Write-Host '  .\findoc.ps1 DemoBootstrap Explicit optional demo ingestion/backfill'
            Write-Host '  .\findoc.ps1 VoiceConfig   Secure interactive ElevenLabs configuration'
        }
        'SetupAndRun' {
            try { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Root\scripts\runtime\setup.ps1"; if ($LASTEXITCODE -ne 0) { throw 'Setup failed' } }
            catch { if (Test-Path -LiteralPath $python) { & $python "$Root\scripts\oneclick_qa.py" --setup-failed }; throw }
            Invoke-CheckedPython @('scripts/oneclick_qa.py')
            Start-FinDoc
        }
        'Setup' { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$Root\scripts\runtime\setup.ps1"; if ($LASTEXITCODE -ne 0) { throw 'Setup failed' } }
        'Run' { Start-FinDoc }
        'Stop' { Stop-FinDoc }
        'QA' { Invoke-CheckedPython @('scripts/oneclick_qa.py') }
        'Evaluate' { Invoke-CheckedPython @('scripts/evaluation/run_evaluation.py') }
        'Worker' { Invoke-CheckedPython @('-m','app.investment.worker','--workspace-root',$Root) }
        'Backend' { Invoke-CheckedPython @('-m','uvicorn','app.main:app','--app-dir','backend','--host','127.0.0.1','--port','8000') }
        'Frontend' { Push-Location frontend; try { & npm.cmd run dev -- --host 127.0.0.1; if ($LASTEXITCODE -ne 0) { throw 'Vite failed' } } finally { Pop-Location } }
        'MCP' { Invoke-CheckedPython @('-m','uvicorn','server:app','--app-dir','mcp-server','--host','127.0.0.1','--port','8010') }
        'MCPProtocol' { Invoke-CheckedPython @('mcp-server/mcp_stdio.py') }
        'RuntimeCheck' { Invoke-CheckedPython @('scripts/diagnostics/check_live_services.py') }
        'GoldCheck' { Invoke-CheckedPython @('scripts/diagnostics/check_gold_v64.py') }
        'Graph' { Invoke-CheckedPython @('scripts/diagnostics/board_graph.py') }
        'DemoBootstrap' { Invoke-CheckedPython @('scripts/maintenance/bootstrap.py'); Invoke-CheckedPython @('scripts/maintenance/backfill_structured.py') }
        'VoiceConfig' { Set-FinDocVoice }
    }
} catch {
    Write-Error $_
    exit 1
}
