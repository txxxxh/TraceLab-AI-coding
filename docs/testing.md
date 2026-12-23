# Testing Guide

TraceLab uses four automated test layers. The same Python entry point runs on Windows, Linux, and macOS. See [test-report.md](test-report.md) for the latest recorded test results, coverage breakdown, and performance metrics.

## Requirements

- Python 3.12 or newer
- Node.js 22 or newer for frontend tests
- Git

Docker, a Redis server, and an external LLM API are not required for the default test gate. Tests that need a real service must use the `real_service` marker and are excluded by default.

## Docker exam acceptance

With the development dependencies installed and Docker running in Linux container mode,
run these commands from the repository root using the project Python environment.

```sh
docker build -t tracelab-python-runner:3.12-v1 -f runners/python/Dockerfile .
docker build -t tracelab-gcc-runner:14-v1 runners/gcc
docker pull node:22-slim
python -m pytest -v -rs -m real_service
python -m pytest -v -rs tests/unit/test_harness.py::test_runner_abort_in_docker
```

Check for skips when images or the Docker daemon are unavailable. The four
exam cases use a temporary database and FastAPI clients. Each examiner creates
a question and opens an exam. The candidate joins, requests a demo hint,
saves code, runs public and hidden tests in Docker and submits. The examiner
then grades the submission. These tests use no external model credentials.

## Install dependencies

From the repository root, create or activate a virtual environment and install development dependencies.

```text
python -m venv .venv
```

Windows PowerShell:

```text
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

Linux or macOS:

```text
.venv/bin/python -m pip install -r requirements-dev.txt
```

The commands below use `python`. When a virtual environment is active, this resolves to that environment. On Windows, `run_tests.ps1` calls the Python executable from `PATH` and does not call `npm`, so PowerShell execution policy does not affect Node test execution.

## Test layers

### Unit tests

Unit tests in `tests/unit/` cover pure logic, queue contracts, configuration, data conversion, infrastructure adapters, and the cross-platform runner. They use fakes and temporary data instead of live services.

```text
python scripts/test.py unit
```

### Integration tests

Integration tests in `tests/integration/` cover FastAPI routes, authentication, CSRF, database state, session lifecycle, exam flows, question bank versioning, candidate records, and mocked LLM behavior.

```text
python scripts/test.py integration
```

### Performance tests

Performance tests in `tests/performance/` (marked with `performance`) verify core API read latency SLAs, end-to-end session lifecycle latency, multi-candidate concurrent join/save stability, test queue concurrency throughput, and pure-Python scoring/structural check throughput.

```text
python scripts/test.py performance
```

### Frontend automation tests

Frontend tests in `tests/frontend/` use Node's built-in `node:test` runner. They exercise DOM-free JavaScript helpers without a browser.

```text
python scripts/test.py frontend
npm run test:coverage
```

Automation describes how tests are executed. Unit, integration, and frontend tests describe what is under test.

## Common commands

```text
python scripts/test.py all
python scripts/test.py backend
python scripts/test.py coverage
python scripts/test.py performance
python scripts/test.py quick
python scripts/test.py static
```

`all` runs unit, integration, performance, frontend, and Python compilation checks. `backend` runs the three Python layers (unit, integration, performance). `coverage` runs the combined unit + integration + smoke suite with the 80% coverage gate (`--cov-fail-under=80`), matching CI. `quick` runs unit, integration, and frontend tests without coverage or HTML reports. `static` runs `python -m compileall -q app.py tasks tests`.

The PowerShell compatibility wrapper automatically prefers `.venv\Scripts\python.exe` when present and provides Windows switches:

```text
.\run_tests.ps1
.\run_tests.ps1 -BackendOnly
.\run_tests.ps1 -FrontendOnly
.\run_tests.ps1 -PerformanceOnly
.\run_tests.ps1 -Coverage
.\run_tests.ps1 -Quick
```

The application startup script remains separate from test execution.

```text
./start.sh
```

## Reports

Reports are written to `reports/` and ignored by Git.

- `junit-unit.xml`, `coverage-unit.xml`, and `coverage-unit/` identify unit coverage.
- `junit-integration.xml`, `coverage-integration.xml`, and `coverage-integration/` identify integration coverage.
- `junit-performance.xml` and `pytest-performance-report.html` contain the performance suite report.
- `junit-combined.xml`, `coverage-combined.xml`, `coverage-combined/`, and `pytest-combined-report.html` contain the combined coverage gate report.
- `pytest-unit-report.html` and `pytest-integration-report.html` contain the layer-specific HTML reports.
- `frontend-tap.txt` contains the Node test output.

If one layer fails, later independent layers still run. The final command exits non-zero when a layer fails, times out, or cannot start. Reports created before a failure remain available.

## Real-service tests

Register real-service tests with the `real_service` pytest marker. Default commands pass `-m "not real_service"`. To opt in, pass `--include-real-services` to the Python runner. Marked tests must check their own service and call `pytest.skip` with the service name and reason when unavailable. A skip appears in terminal, JUnit, and HTML reports and does not fail the run.

## Adding tests

- Put pure logic and deterministic fakes in `tests/unit/`.
- Put route and persistence flows in `tests/integration/`.
- Put browser-independent JavaScript helpers in `tests/frontend/`.
- Use unique users and temporary databases from the existing fixtures.
- Do not write to the repository `data/` directory.
- Run the narrowest layer first, then run `python scripts/test.py all` before committing.

## Troubleshooting

- If pytest cannot collect `redis`, activate the virtual environment and reinstall `requirements-dev.txt`.
- If Node is missing, install Node.js 22 and ensure `node` is available on `PATH`.
- If `.pytest_tmp` cannot be removed on Windows, close processes holding files in that directory and rerun the command.
- If a report is missing, inspect the terminal output for a missing executable, timeout, or failed test collection. The runner returns a non-zero exit code for all three cases.

## CI

GitLab CI (`.gitlab-ci.yml`) triggers on `main` branch pushes and Merge Request pipelines, running three parallel jobs in the `test` stage:

- `backend-test` (`python:3.12`): runs `compileall` plus the functional/unit `pytest` suite (`-m "not real_service and not performance"`) with an 80% coverage threshold, uploading `reports/` (JUnit XML, HTML report, and Cobertura/HTML coverage) as artifacts.
- `performance-test` (`python:3.12`): runs `tests/performance` (`-m "not real_service"`) and uploads JUnit/HTML reports as artifacts.
- `frontend-test` (`node:22`): runs `npm test` (TAP artifact `reports/frontend-tap.txt`) and `npm run test:coverage`.
