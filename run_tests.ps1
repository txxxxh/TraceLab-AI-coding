<#[
TraceLab test entry point for Windows PowerShell.

The implementation lives in scripts/test.py so the same commands work on
Windows, Linux, and macOS. Run this file from any directory.

Examples:
  .\run_tests.ps1
  .\run_tests.ps1 -BackendOnly
  .\run_tests.ps1 -FrontendOnly
  .\run_tests.ps1 -Quick
#>
[CmdletBinding()]
param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$Quick
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Get-Command python -ErrorAction SilentlyContinue
if (-not $Python) {
    Write-Error "Python 3.12 or newer is required. Install Python and retry."
}

$command = "all"
if ($BackendOnly) { $command = "backend" }
if ($FrontendOnly) { $command = "frontend" }
if ($Quick) { $command = "quick" }

& $Python.Source (Join-Path $Root "scripts\test.py") $command
exit $LASTEXITCODE
