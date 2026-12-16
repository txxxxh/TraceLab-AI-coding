from pathlib import Path
import re
import shutil
import subprocess

import pytest


ROOT_DIR = Path(__file__).resolve().parent.parent
START_PS1 = ROOT_DIR / "start.ps1"
START_BAT = ROOT_DIR / "start.bat"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("script_path", [START_PS1, START_BAT], ids=["start.ps1", "start.bat"])
def test_windows_scripts_define_python_and_gcc_runner_defaults(script_path: Path):
    content = _read_text(script_path)
    assert "PYTHON_RUNNER_IMAGE" in content
    assert "tracelab-python-runner:3.12-v1" in content
    assert "GCC_RUNNER_IMAGE" in content
    assert "tracelab-gcc-runner:14-v1" in content


def test_start_ps1_builds_both_images_and_reports_failures_separately():
    content = _read_text(START_PS1)

    # Respects existing environment variables before applying defaults
    assert re.search(
        r'if\s*\(-not\s+\$env:PYTHON_RUNNER_IMAGE\)\s*\{\s*\$env:PYTHON_RUNNER_IMAGE\s*=\s*"tracelab-python-runner:3\.12-v1"\s*\}',
        content,
    )
    assert re.search(
        r'if\s*\(-not\s+\$env:GCC_RUNNER_IMAGE\)\s*\{\s*\$env:GCC_RUNNER_IMAGE\s*=\s*"tracelab-gcc-runner:14-v1"\s*\}',
        content,
    )

    # Builds both Python and GCC runner images via docker build
    assert "docker build -t $ImageTag -f $DockerfilePath ." in content
    assert r'-DockerfilePath "runners\python\Dockerfile"' in content
    assert r'-DockerfilePath "runners\gcc\Dockerfile"' in content
    assert "-ImageTag $env:PYTHON_RUNNER_IMAGE" in content
    assert "-ImageTag $env:GCC_RUNNER_IMAGE" in content

    # Reports separate impact hints for Python and C/C++
    assert "Python 题目将无法运行隐藏测试" in content
    assert "C/C++ 题目将无法编译和运行隐藏测试" in content
    assert "构建失败" in content
    assert "构建跳过" in content

    # Starts uvicorn regardless of docker build warnings
    assert "-m uvicorn app:app" in content


def test_start_bat_builds_both_images_and_reports_failures_separately():
    content = _read_text(START_BAT)

    # Respects existing environment variables before applying defaults
    assert 'if "%PYTHON_RUNNER_IMAGE%"=="" set "PYTHON_RUNNER_IMAGE=tracelab-python-runner:3.12-v1"' in content
    assert 'if "%GCC_RUNNER_IMAGE%"=="" set "GCC_RUNNER_IMAGE=tracelab-gcc-runner:14-v1"' in content

    # Builds both Python and GCC runner images via docker build
    assert r'docker build -t "%PYTHON_RUNNER_IMAGE%" -f runners\python\Dockerfile .' in content
    assert r'docker build -t "%GCC_RUNNER_IMAGE%" -f runners\gcc\Dockerfile .' in content

    # Reports separate failure and missing-Dockerfile diagnostics for Python and GCC
    assert "Python 评测镜像 %PYTHON_RUNNER_IMAGE% 构建失败" in content
    assert "GCC 评测镜像 %GCC_RUNNER_IMAGE% 构建失败" in content
    assert "Python 评测镜像 %PYTHON_RUNNER_IMAGE% 构建跳过" in content
    assert "GCC 评测镜像 %GCC_RUNNER_IMAGE% 构建跳过" in content
    assert "Python 题目将无法运行隐藏测试" in content
    assert "C/C++ 题目将无法编译和运行隐藏测试" in content

    # Starts uvicorn
    assert "python -m uvicorn app:app" in content


@pytest.mark.parametrize("script_path", [START_PS1, START_BAT], ids=["start.ps1", "start.bat"])
def test_windows_scripts_explain_structural_only_when_docker_unavailable(script_path: Path):
    content = _read_text(script_path)

    # Both "not installed" and "not running" branches must exist
    assert "未安装 Docker" in content
    assert "Docker 尚未启动" in content

    # Both unavailable paths must explicitly mention Python, C, C++ structural-only mode
    structural_mentions = re.findall(r"Python、C、C\+\+\s*均只做结构检查", content)
    assert len(structural_mentions) >= 2


def test_start_bat_echo_lines_avoid_unescaped_ascii_parens():
    """Unescaped ')' in echo statements inside IF (...) blocks breaks cmd.exe parsing."""
    lines = _read_text(START_BAT).splitlines()
    for lineno, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.lower().startswith("echo "):
            assert "(" not in stripped and ")" not in stripped, (
                f"start.bat line {lineno} contains ASCII parenthesis in echo statement: {line}"
            )


def test_start_ps1_parses_cleanly_with_powershell():
    shell = shutil.which("powershell") or shutil.which("pwsh")
    if not shell:
        pytest.skip("PowerShell is not installed in this environment")

    parse_cmd = (
        "$tokens = $null; $errors = $null; "
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{START_PS1}', [ref]$tokens, [ref]$errors); "
        "if ($errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_.Message }; exit 1 }"
    )
    result = subprocess.run(
        [shell, "-NoProfile", "-Command", parse_cmd],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"PowerShell syntax check failed:\n{result.stderr}\n{result.stdout}"
