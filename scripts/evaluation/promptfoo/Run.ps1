param([switch]$Install,[string]$OutputPath)
$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$runtime=Join-Path $root '.findoc\tools\promptfoo'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
if($Install){
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'package.json'),(Join-Path $PSScriptRoot 'package-lock.json') -Destination $runtime
    & npm --prefix $runtime ci --ignore-scripts --omit=optional --no-audit --no-fund
    if($LASTEXITCODE -ne 0){throw 'Promptfoo installation failed; existing pytest remains independent.'}
    if($env:OS -eq 'Windows_NT'){
        & npm --prefix $runtime install --no-save --ignore-scripts --omit=optional --no-audit --no-fund '@libsql/win32-x64-msvc@0.5.29'
        if($LASTEXITCODE -ne 0){throw 'Promptfoo Windows binding installation failed.'}
    }
}
$cli=Join-Path $runtime 'node_modules\promptfoo\dist\src\entrypoint.js'
if(-not(Test-Path -LiteralPath $cli)){throw 'Install this optional evaluator with .\scripts\evaluation\promptfoo\Run.ps1 -Install'}
$env:PROMPTFOO_PYTHON=Join-Path $root 'backend\.venv\Scripts\python.exe'
$env:PROMPTFOO_DISABLE_TELEMETRY='1'
$env:PROMPTFOO_DISABLE_UPDATE='1'
$env:PROMPTFOO_CONFIG_DIR=Join-Path $root '.findoc\promptfoo-runtime'
$output=if($OutputPath){[System.IO.Path]::GetFullPath($OutputPath)}else{Join-Path $root '.findoc\promptfoo-results.json'}
New-Item -ItemType Directory -Path (Split-Path $output -Parent) -Force | Out-Null
& node $cli eval -c (Join-Path $PSScriptRoot 'promptfooconfig.yaml') --no-cache --no-write --no-progress-bar --no-table -o $output
if($LASTEXITCODE -ne 0){throw 'Offline Promptfoo boundary evaluation failed.'}
