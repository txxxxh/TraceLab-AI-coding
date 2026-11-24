# TraceLab 一键启动（Windows PowerShell）
# 用法：在项目根目录执行  powershell -ExecutionPolicy Bypass -File .\start.ps1

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

Write-Host "正在准备 TraceLab 运行环境..."

# 优先 py 启动器，其次 python
$python = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }

# 虚拟环境不存在时创建
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "正在创建虚拟环境 .venv ..."
    & $python -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[错误] 创建虚拟环境失败，请确认已安装 Python 3.10 及以上版本并加入 PATH。" -ForegroundColor Red
        exit 1
    }
}

& ".venv\Scripts\Activate.ps1"

Write-Host "正在安装/更新依赖 ..."
& .venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "[错误] 依赖安装失败，请检查网络连接或 requirements.txt。" -ForegroundColor Red
    exit 1
}

# Python 评测容器在考试时禁用网络，先构建包含题目依赖的本地镜像
if (-not $env:PYTHON_RUNNER_IMAGE) { $env:PYTHON_RUNNER_IMAGE = "tracelab-python-runner:3.12-v1" }

if (Get-Command docker -ErrorAction SilentlyContinue) {
    docker info *> $null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "正在检查 Python 评测镜像（依赖未变化时使用 Docker 缓存）..."
        docker build -t $env:PYTHON_RUNNER_IMAGE -f "runners\python\Dockerfile" .
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[警告] 评测镜像构建失败，考试将降级为仅做语法检查，不影响服务启动。" -ForegroundColor Yellow
        }
    } else {
        Write-Host "提示：Docker 尚未启动，暂时跳过评测镜像构建。"
    }
} else {
    Write-Host "提示：未安装 Docker，暂时跳过评测镜像构建。"
}

Write-Host ""
Write-Host "服务已启动，请访问：http://127.0.0.1:8000"
& .venv\Scripts\python.exe -m uvicorn app:app --reload --host 127.0.0.1 --port 8000
