<#
TraceLab 一键测试脚本：运行后端（pytest）+ 前端（Node）测试并生成报告。

用法（在项目根目录运行）：
  .\run_tests.ps1               # 全部测试 + 完整报告（含 80% 覆盖率门槛）
  .\run_tests.ps1 -BackendOnly  # 只跑后端测试 + 报告
  .\run_tests.ps1 -FrontendOnly # 只跑前端测试 + 报告
  .\run_tests.ps1 -Quick        # 只跑全部测试，不生成报告

若 PowerShell 执行策略限制脚本运行，可临时执行：
  powershell -ExecutionPolicy Bypass -File .\run_tests.ps1
#>
[CmdletBinding()]
param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$Quick
)

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Write-Error "未找到虚拟环境：$Python"
    Write-Error "请先安装依赖：python -m venv .venv; .venv\Scripts\python.exe -m pip install -r requirements-dev.txt"
    exit 1
}

$backendCode = 0
$frontendCode = 0
$runBackend = -not $FrontendOnly
$runFrontend = -not $BackendOnly

if ($runBackend) {
    if ($Quick) {
        Write-Host "`n=== 后端测试（pytest） ===" -ForegroundColor Cyan
        & $Python -m pytest -q
        $backendCode = $LASTEXITCODE
    } else {
        New-Item -ItemType Directory -Force -Path reports | Out-Null
        Write-Host "`n=== 后端测试 + 报告 ===" -ForegroundColor Cyan
        $pytestArgs = @(
            "-q",
            "--junitxml=reports/junit.xml",
            "--html=reports/pytest-report.html",
            "--self-contained-html",
            "--cov=app",
            "--cov=tasks",
            "--cov-report=term-missing",
            "--cov-report=xml:reports/coverage.xml",
            "--cov-report=html:reports/coverage",
            "--cov-fail-under=80"
        )
        & $Python -m pytest @pytestArgs
        $backendCode = $LASTEXITCODE
    }
}

if ($runFrontend) {
    if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
        Write-Warning "未找到 Node.js，跳过前端测试"
    } else {
        Write-Host "`n=== 前端测试（node:test） ===" -ForegroundColor Cyan
        if ($Quick) {
            & npm test
            $frontendCode = $LASTEXITCODE
        } else {
            New-Item -ItemType Directory -Force -Path reports | Out-Null
            $tap = & npm test 2>&1
            $frontendCode = $LASTEXITCODE
            $tap | Out-File -FilePath reports/frontend-tap.txt -Encoding utf8
            Write-Host "前端报告已写入 reports/frontend-tap.txt"
        }
    }
}

if (-not $Quick -and $runBackend) {
    Write-Host "`n报告产物：" -ForegroundColor Green
    Write-Host "  reports/pytest-report.html   （单文件 HTML 测试报告）"
    Write-Host "  reports/junit.xml            （JUnit 格式）"
    Write-Host "  reports/coverage/index.html  （覆盖率 HTML）"
    Write-Host "  reports/coverage.xml         （覆盖率 XML）"
}

Write-Host ""
if ($backendCode -ne 0 -or $frontendCode -ne 0) {
    Write-Host "测试失败（backend=$backendCode, frontend=$frontendCode）" -ForegroundColor Red
    exit 1
}
Write-Host "全部通过" -ForegroundColor Green
exit 0
