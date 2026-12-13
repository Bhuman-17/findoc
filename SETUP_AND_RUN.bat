@echo off
setlocal
cd /d "%~dp0"
title FinDoc - Setup / Mandatory QA / Launch
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0findoc.ps1" -Action SetupAndRun
if errorlevel 1 (
  echo [BLOCKED] Setup, mandatory QA or launch failed. Read the PowerShell output and .findoc\qa\LATEST_REPORT.md.
  pause
  exit /b 1
)
endlocal
