# FinDoc local PostgreSQL helper (Windows).
# It starts the SAME PostgreSQL major version that created PG_DATA_DIR.
# If the matching runtime is not currently on PATH, it discovers Conda/Miniforge
# environments automatically. As a last automatic repair, it creates a small
# Conda environment (findoc_pg<major>) containing the matching PostgreSQL runtime.

function Get-FinDocEnvValue {
    param(
        [Parameter(Mandatory=$true)][string]$Root,
        [Parameter(Mandatory=$true)][string]$Name,
        [string]$Default = ''
    )
    $envFile = Join-Path $Root '.env'
    if (-not (Test-Path $envFile)) { return $Default }
    foreach ($line in Get-Content $envFile) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith('#')) { continue }
        $idx = $trimmed.IndexOf('=')
        if ($idx -lt 1) { continue }
        $key = $trimmed.Substring(0, $idx).Trim()
        if ($key -eq $Name) {
            return $trimmed.Substring($idx + 1).Trim().Trim('"').Trim("'")
        }
    }
    return $Default
}

function Test-FinDocPort {
    param([int]$Port)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
        if (-not $async.AsyncWaitHandle.WaitOne(700, $false)) { return $false }
        $client.EndConnect($async)
        return $true
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Get-PgCtlMajor {
    param([Parameter(Mandatory=$true)][string]$Path)
    try {
        $versionText = (& $Path --version 2>$null | Out-String).Trim()
        if ($versionText -match '(\d+)(?:\.\d+)?') { return [int]$Matches[1] }
    } catch {}
    return $null
}

function Add-UniquePath {
    param(
        [Parameter(Mandatory=$true)]$List,
        [string]$Path
    )
    if ($Path -and (Test-Path $Path) -and -not $List.Contains($Path)) {
        $List.Add($Path)
    }
}

function Get-CondaExecutables {
    $items = New-Object System.Collections.Generic.List[string]

    if ($env:CONDA_EXE) { Add-UniquePath -List $items -Path $env:CONDA_EXE }

    try {
        $cmd = Get-Command conda.exe -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source) { Add-UniquePath -List $items -Path $cmd.Source }
        $cmd = Get-Command conda -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source) { Add-UniquePath -List $items -Path $cmd.Source }
    } catch {}

    $roots = New-Object System.Collections.Generic.List[string]
    foreach ($root in @(
        "$env:USERPROFILE\miniforge3",
        "$env:USERPROFILE\Miniforge3",
        "$env:USERPROFILE\miniconda3",
        "$env:USERPROFILE\Miniconda3",
        "$env:USERPROFILE\anaconda3",
        "$env:LOCALAPPDATA\miniforge3",
        "$env:LOCALAPPDATA\Miniforge3",
        "$env:LOCALAPPDATA\miniconda3",
        "$env:LOCALAPPDATA\Miniconda3",
        'C:\miniforge3',
        'C:\Miniforge3',
        'C:\miniconda3',
        'C:\Miniconda3',
        'C:\ProgramData\miniforge3',
        'C:\ProgramData\Miniforge3',
        'C:\ProgramData\miniconda3',
        'C:\ProgramData\Miniconda3'
    )) {
        if ($root -and (Test-Path $root) -and -not $roots.Contains($root)) { $roots.Add($root) }
    }

    # Detect non-standard user installs such as C:\Users\<user>\something-miniforge.
    foreach ($base in @($env:USERPROFILE, $env:LOCALAPPDATA)) {
        if (-not $base -or -not (Test-Path $base)) { continue }
        try {
            Get-ChildItem $base -Directory -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -match '(?i)(miniforge|miniconda|anaconda|mambaforge|conda)' } |
                ForEach-Object {
                    if (-not $roots.Contains($_.FullName)) { $roots.Add($_.FullName) }
                }
        } catch {}
    }

    foreach ($root in $roots) {
        foreach ($candidate in @(
            (Join-Path $root 'Scripts\conda.exe'),
            (Join-Path $root '_conda.exe'),
            (Join-Path $root 'condabin\conda.bat')
        )) {
            Add-UniquePath -List $items -Path $candidate
        }
    }

    return $items
}

function Invoke-CondaCapture {
    param(
        [Parameter(Mandatory=$true)][string]$Conda,
        [Parameter(Mandatory=$true)][string[]]$Arguments
    )
    try {
        $output = & $Conda @Arguments 2>$null | Out-String
        if ($LASTEXITCODE -eq 0) { return $output }
    } catch {}
    return $null
}

function Get-CondaEnvPaths {
    $paths = New-Object System.Collections.Generic.List[string]

    if ($env:CONDA_PREFIX -and (Test-Path $env:CONDA_PREFIX)) {
        $paths.Add($env:CONDA_PREFIX)
    }

    foreach ($conda in Get-CondaExecutables) {
        $jsonText = Invoke-CondaCapture -Conda $conda -Arguments @('env','list','--json')
        if (-not $jsonText) { continue }
        try {
            $obj = $jsonText | ConvertFrom-Json
            foreach ($p in $obj.envs) {
                if ($p -and (Test-Path $p) -and -not $paths.Contains($p)) { $paths.Add($p) }
            }
        } catch {}
    }
    return $paths
}

function Get-PgCtlCandidates {
    param([string]$Root)
    $items = New-Object System.Collections.Generic.List[string]

    # Optional explicit override. Normally not needed.
    if ($Root) {
        $explicit = Get-FinDocEnvValue -Root $Root -Name 'PG_CTL_PATH' -Default ''
        Add-UniquePath -List $items -Path $explicit
    }

    # 1) Active and all discoverable Conda/Miniforge environments.
    foreach ($envPath in Get-CondaEnvPaths) {
        foreach ($relative in @('Library\bin\pg_ctl.exe', 'bin\pg_ctl.exe')) {
            Add-UniquePath -List $items -Path (Join-Path $envPath $relative)
        }
    }

    # 2) Anything already on PATH.
    try {
        $cmd = Get-Command pg_ctl.exe -ErrorAction SilentlyContinue
        if (-not $cmd) { $cmd = Get-Command pg_ctl -ErrorAction SilentlyContinue }
        if ($cmd -and $cmd.Source) { Add-UniquePath -List $items -Path $cmd.Source }
    } catch {}

    # 3) Common install locations under the user profile, including non-standard Miniforge names.
    foreach ($base in @($env:USERPROFILE, $env:LOCALAPPDATA)) {
        if (-not $base -or -not (Test-Path $base)) { continue }
        try {
            Get-ChildItem $base -Filter pg_ctl.exe -File -Recurse -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -match '(?i)(conda|miniforge|miniconda|anaconda|mamba|python_env)' } |
                ForEach-Object { Add-UniquePath -List $items -Path $_.FullName }
        } catch {}
    }

    # 4) System PostgreSQL installations are last because they may be a different major version.
    try {
        Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\pg_ctl.exe' -ErrorAction SilentlyContinue |
            ForEach-Object { Add-UniquePath -List $items -Path $_.FullName }
    } catch {}

    return $items
}

function Install-MatchingPostgresWithConda {
    param(
        [Parameter(Mandatory=$true)][int]$Major,
        [Parameter(Mandatory=$true)][string]$Root
    )

    $condas = @(Get-CondaExecutables)
    if ($condas.Count -eq 0) { return $null }

    $conda = $condas[0]
    $envName = "findoc_pg$Major"
    Write-Host "[AUTO-REPAIR] PostgreSQL $Major runtime is missing." -ForegroundColor Yellow
    Write-Host "[AUTO-REPAIR] Creating Conda environment '$envName' with PostgreSQL $Major + pgvector..." -ForegroundColor Yellow
    Write-Host "This is a one-time step and can take a few minutes." -ForegroundColor DarkYellow

    # Try PostgreSQL + pgvector first so CREATE EXTENSION vector works with this runtime.
    & $conda create -y -n $envName -c conda-forge "postgresql=$Major" pgvector
    $exit = $LASTEXITCODE
    if ($exit -ne 0) {
        Write-Host "[WARN] PostgreSQL + pgvector install failed together. Retrying PostgreSQL $Major runtime only..." -ForegroundColor Yellow
        & $conda create -y -n $envName -c conda-forge "postgresql=$Major"
        if ($LASTEXITCODE -ne 0) { return $null }
    }

    # Rediscover the newly created environment and return its pg_ctl.
    foreach ($envPath in Get-CondaEnvPaths) {
        if ((Split-Path $envPath -Leaf) -ne $envName) { continue }
        foreach ($relative in @('Library\bin\pg_ctl.exe', 'bin\pg_ctl.exe')) {
            $candidate = Join-Path $envPath $relative
            if ((Test-Path $candidate) -and ((Get-PgCtlMajor -Path $candidate) -eq $Major)) {
                return $candidate
            }
        }
    }
    return $null
}

function Show-PgLogTail {
    param([string]$LogPath)
    if (Test-Path $LogPath) {
        Write-Host "`nLast PostgreSQL log lines ($LogPath):" -ForegroundColor Yellow
        Get-Content $LogPath -Tail 30 | ForEach-Object { Write-Host "  $_" -ForegroundColor DarkYellow }
    }
}

function Start-FinDocPostgres {
    param([Parameter(Mandatory=$true)][string]$Root)

    $pgData = Get-FinDocEnvValue -Root $Root -Name 'PG_DATA_DIR' -Default 'C:\pgdata'
    $portText = Get-FinDocEnvValue -Root $Root -Name 'DB_PORT' -Default '9000'
    $port = 9000
    [void][int]::TryParse($portText, [ref]$port)

    if (Test-FinDocPort $port) {
        Write-Host "[OK] PostgreSQL is already listening on port $port." -ForegroundColor Green
        return
    }

    if (-not (Test-Path $pgData)) {
        throw "PostgreSQL data directory not found: $pgData"
    }

    $pgVersionFile = Join-Path $pgData 'PG_VERSION'
    if (-not (Test-Path $pgVersionFile)) {
        throw "PG_VERSION was not found in $pgData. This does not look like an initialized PostgreSQL data directory."
    }

    $expectedText = (Get-Content $pgVersionFile -Raw).Trim()
    $expectedMajor = $null
    if ($expectedText -match '^(\d+)') { $expectedMajor = [int]$Matches[1] }
    if (-not $expectedMajor) { throw "Could not read PostgreSQL major version from $pgVersionFile" }

    Write-Host "Course database: $pgData (PostgreSQL major $expectedMajor)" -ForegroundColor DarkCyan

    $matching = @()
    # Reuse the cluster's previously used binary before expensive profile scans.
    # Only a pg_ctl sibling of a named postgres executable with the right major
    # is accepted; postmaster.opts is parsed as data, never evaluated as code.
    $fastCandidates = New-Object System.Collections.Generic.List[string]
    Add-UniquePath -List $fastCandidates -Path (Get-FinDocEnvValue -Root $Root -Name 'PG_CTL_PATH' -Default '')
    $optsPath = Join-Path $pgData 'postmaster.opts'
    if (Test-Path -LiteralPath $optsPath) {
        $opts = Get-Content -LiteralPath $optsPath -Raw
        if ($opts -match '^"?(.+?postgres\.exe)"?\s') {
            Add-UniquePath -List $fastCandidates -Path (Join-Path (Split-Path -Parent $Matches[1]) 'pg_ctl.exe')
        }
    }
    $pathCtl = Get-Command pg_ctl.exe -ErrorAction SilentlyContinue
    if ($pathCtl) { Add-UniquePath -List $fastCandidates -Path $pathCtl.Source }
    foreach ($candidate in $fastCandidates) {
        if ((Get-PgCtlMajor -Path $candidate) -eq $expectedMajor) { $matching += $candidate; break }
    }
    $all = if ($matching.Count) { @($matching) } else { @(Get-PgCtlCandidates -Root $Root) }
    foreach ($candidate in $all) {
        $major = Get-PgCtlMajor -Path $candidate
        if ($major) {
            Write-Host "Found pg_ctl v$major -> $candidate" -ForegroundColor DarkGray
            if ($major -eq $expectedMajor -and $candidate -notin $matching) { $matching += $candidate }
        }
    }

    # Single-click repair: install a matching runtime through the user's existing Conda/Miniforge.
    if ($matching.Count -eq 0) {
        $installed = Install-MatchingPostgresWithConda -Major $expectedMajor -Root $Root
        if ($installed) {
            Write-Host "[OK] Installed/found matching pg_ctl -> $installed" -ForegroundColor Green
            $matching += $installed
        }
    }

    if ($matching.Count -eq 0) {
        $details = if ($all.Count -gt 0) { ($all | ForEach-Object { "$(Get-PgCtlMajor -Path $_): $_" }) -join '; ' } else { 'none' }
        throw "C:\pgdata requires PostgreSQL $expectedMajor, but no matching pg_ctl was found (found: $details). Miniforge/Conda could not be auto-repaired. Open Miniforge Prompt once and run: conda install -n python_env -c conda-forge postgresql=$expectedMajor pgvector"
    }

    # IMPORTANT (Windows): keep the pg_ctl startup log OUTSIDE PGDATA.
    # When PostgreSQL is recovering after an unclean shutdown it fsyncs files in
    # the data directory. If pg_ctl has PGDATA\logfile open, Windows can return
    # a sharing violation and recovery stalls.
    $logDir = Join-Path $env:LOCALAPPDATA 'FinDoc-Analyzer\postgres'
    if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Force -Path $logDir | Out-Null }
    $logPath = Join-Path $logDir "postgres-$port.log"

    # A previous failed start can leave a stale postmaster.pid. pg_ctl/postgres
    # normally handles a stale file itself, so we do NOT delete it blindly.
    # First check whether PostgreSQL thinks this cluster is already running.
    foreach ($pgCtl in $matching) {
        try {
            & $pgCtl -D $pgData status *> $null
            if ($LASTEXITCODE -eq 0) {
                Write-Host "PostgreSQL process exists for $pgData; waiting for port $port..." -ForegroundColor Yellow
                for ($i=0; $i -lt 90; $i++) {
                    if (Test-FinDocPort $port) {
                        Write-Host "[OK] PostgreSQL $expectedMajor is ready on port $port." -ForegroundColor Green
                        return
                    }
                    Start-Sleep -Seconds 1
                }
                Write-Host "[WARN] A PostgreSQL process exists but port $port did not become ready. Attempting a clean restart." -ForegroundColor Yellow
                & $pgCtl -D $pgData stop -m fast -w -t 60 *> $null
                Start-Sleep -Seconds 2
            }
        } catch {}
        break
    }

    $lastFailure = ''
    foreach ($pgCtl in $matching) {
        Write-Host "Starting PostgreSQL $expectedMajor using: $pgCtl" -ForegroundColor Cyan
        Write-Host "Startup log: $logPath" -ForegroundColor DarkGray
        try {
            # Allow enough time for crash recovery. Earlier course clusters can
            # legitimately need >25 seconds after an interrupted shutdown.
            & $pgCtl -D $pgData -l $logPath start -w -t 90 -o "-p $port"
            $exit = $LASTEXITCODE

            # Even if pg_ctl returns non-zero, the server may still finish its
            # recovery a moment later. Poll the actual TCP port before failing.
            for ($i=0; $i -lt 20; $i++) {
                if (Test-FinDocPort $port) {
                    Write-Host "[OK] PostgreSQL $expectedMajor started on port $port." -ForegroundColor Green
                    return
                }
                Start-Sleep -Seconds 1
            }
            $lastFailure = "pg_ctl exited with code $exit"
        } catch {
            $lastFailure = $_.Exception.Message
        }
    }

    Show-PgLogTail -LogPath $logPath
    Write-Host "`nNote: API keys/.env values are NOT involved in PostgreSQL startup." -ForegroundColor Cyan
    throw "PostgreSQL $expectedMajor did not start on port $port. $lastFailure See the log output above."
}
