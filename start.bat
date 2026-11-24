@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo 正在准备 TraceLab 运行环境...

rem 优先使用 py 启动器，其次 python
set "PYTHON=python"
where py >nul 2>&1
if not errorlevel 1 set "PYTHON=py"

rem 虚拟环境不存在时创建
if not exist ".venv\Scripts\python.exe" (
    echo 正在创建虚拟环境 .venv ...
    %PYTHON% -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请确认已安装 Python 3.10 及以上版本并加入 PATH。
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"

echo 正在安装/更新依赖 ...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络连接或 requirements.txt。
    pause
    exit /b 1
)

rem Python 评测容器在考试时禁用网络，先构建包含题目依赖的本地镜像
if "%PYTHON_RUNNER_IMAGE%"=="" set "PYTHON_RUNNER_IMAGE=tracelab-python-runner:3.12-v1"

where docker >nul 2>&1
if errorlevel 1 (
    echo 提示：未安装 Docker，暂时跳过评测镜像构建。
) else (
    docker info >nul 2>&1
    if errorlevel 1 (
        echo 提示：Docker 尚未启动，暂时跳过评测镜像构建。
    ) else (
        echo 正在检查 Python 评测镜像（依赖未变化时使用 Docker 缓存）...
        docker build -t "%PYTHON_RUNNER_IMAGE%" -f runners\python\Dockerfile .
        if errorlevel 1 (
            echo [警告] 评测镜像构建失败，考试将降级为仅做语法检查，不影响服务启动。
        )
    )
)

echo.
echo 服务已启动，请访问：http://127.0.0.1:8000
python -m uvicorn app:app --reload --host 127.0.0.1 --port 8000
