# CPU tasks overlay their own pinned upstream sources. Never install the
# unmasked task packages in this runner.
FROM tracelab-python-runner:3.12-v1
COPY requirements.txt /tmp/expert.txt
RUN python -m pip install --no-cache-dir --disable-pip-version-check --timeout 80 -r /tmp/expert.txt
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 HOME=/tmp
WORKDIR /workspace
RUN python -m pip install --no-cache-dir --disable-pip-version-check opentelemetry-proto==1.35.0 fastapi==0.116.1 scikit-learn==1.7.1 markdown==3.8.2 tabulate==0.9.0 cloudpathlib==0.21.1
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && apt-get clean
