<#
TraceLab test entry point for Windows PowerShell.

The implementation lives in scripts/test.py so the same commands work on
Windows, Linux, and macOS. Run this file from any directory.

Examples:
  .\run_tests.ps1
  .\run_tests.ps1 -BackendOnly
  .\run_tests.ps1 -FrontendOnly
  .\run_tests.ps1 -PerformanceOnly
  .\run_tests.ps1 -Coverage
  .\run_tests.ps1 -Quick
#>
[CmdletBinding()]
param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$PerformanceOnly,
    [switch]$Coverage,
    [switch]$Quick
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $PythonPath = $VenvPython
} else {
    $Python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $Python) {
        Write-Error "Python 3.12 or newer is required. Install Python and retry."
    }
    $PythonPath = $Python.Source
}

$command = "all"
if ($BackendOnly) { $command = "backend" }
if ($FrontendOnly) { $command = "frontend" }
if ($PerformanceOnly) { $command = "performance" }
if ($Coverage) { $command = "coverage" }
if ($Quick) { $command = "quick" }

& $PythonPath (Join-Path $Root "scripts\test.py") $command
exit $LASTEXITCODE
