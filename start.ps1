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

# 评测容器在考试时禁用网络，先构建包含题目依赖与编译工具链的本地镜像
if (-not $env:PYTHON_RUNNER_IMAGE) { $env:PYTHON_RUNNER_IMAGE = "tracelab-python-runner:3.12-v1" }
if (-not $env:GCC_RUNNER_IMAGE) { $env:GCC_RUNNER_IMAGE = "tracelab-gcc-runner:14-v1" }

function Build-RunnerImage {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $true)][string]$ImageTag,
        [Parameter(Mandatory = $true)][string]$DockerfilePath,
        [Parameter(Mandatory = $true)][string]$ImpactHint
    )

    Write-Host "正在检查 $Label 评测镜像（依赖未变化时使用 Docker 缓存）..."
    if (-not (Test-Path -LiteralPath $DockerfilePath)) {
        Write-Host "[警告] $Label 评测镜像 ($ImageTag) 构建跳过：未找到 $DockerfilePath。$ImpactHint，不影响服务启动。" -ForegroundColor Yellow
        return
    }

    $prevPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        docker build -t $ImageTag -f $DockerfilePath .
        $buildExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevPreference
    }

    if ($buildExitCode -ne 0) {
        Write-Host "[警告] $Label 评测镜像 ($ImageTag) 构建失败（退出码 $buildExitCode），请检查 Docker 网络、基础镜像拉取或 $DockerfilePath。$ImpactHint，不影响服务启动。" -ForegroundColor Yellow
    }
}

if (Get-Command docker -ErrorAction SilentlyContinue) {
    $prevPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        docker info *> $null
        $dockerReady = ($LASTEXITCODE -eq 0)
    } finally {
        $ErrorActionPreference = $prevPreference
    }

    if ($dockerReady) {
        Build-RunnerImage `
            -Label "Python" `
            -ImageTag $env:PYTHON_RUNNER_IMAGE `
            -DockerfilePath "runners\python\Dockerfile" `
            -ImpactHint "Python 题目将无法运行隐藏测试，可能降级或返回 runner error"

        Build-RunnerImage `
            -Label "GCC (C/C++)" `
            -ImageTag $env:GCC_RUNNER_IMAGE `
            -DockerfilePath "runners\gcc\Dockerfile" `
            -ImpactHint "C/C++ 题目将无法编译和运行隐藏测试，可能降级或返回 runner error"
    } else {
        Write-Host "提示：Docker 尚未启动，暂时跳过 Python 与 GCC (C/C++) 评测镜像构建。Docker 不可用时，Python、C、C++ 均只做结构检查，无法运行隐藏测试。" -ForegroundColor Yellow
    }
} else {
    Write-Host "提示：未安装 Docker，暂时跳过 Python 与 GCC (C/C++) 评测镜像构建。Docker 不可用时，Python、C、C++ 均只做结构检查，无法运行隐藏测试。" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "服务已启动，请访问：http://127.0.0.1:8000"
& .venv\Scripts\python.exe -m uvicorn app:app --reload --host 127.0.0.1 --port 8000
