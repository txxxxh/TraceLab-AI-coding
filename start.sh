#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
python -m pip install -r requirements.txt

# Python 评测容器在考试时禁用网络，先构建包含题目依赖的本地镜像。
PYTHON_RUNNER_IMAGE="${PYTHON_RUNNER_IMAGE:-tracelab-python-runner:3.12-v1}"
GCC_RUNNER_IMAGE="${GCC_RUNNER_IMAGE:-tracelab-gcc-runner:14-v1}"
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  echo "正在检查 Python、C 和 C++ 评测镜像（依赖未变化时使用 Docker 缓存）..."
  docker build -t "$PYTHON_RUNNER_IMAGE" -f runners/python/Dockerfile .
  docker build -t "$GCC_RUNNER_IMAGE" -f runners/gcc/Dockerfile .
else
  echo "提示：Docker 尚未启动，暂时跳过评测镜像构建。"
fi
python -m uvicorn app:app --reload --host 127.0.0.1 --port 8000
