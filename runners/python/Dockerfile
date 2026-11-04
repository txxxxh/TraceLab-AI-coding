FROM python:3.12-slim

# 考试期间容器以 --network=none 运行，因此依赖必须预装在评测镜像中。
COPY runners/python/requirements.txt /tmp/runner-requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/runner-requirements.txt

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /workspace
