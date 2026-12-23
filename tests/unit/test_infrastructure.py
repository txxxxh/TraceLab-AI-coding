"""Backend infrastructure paths previously uncovered by the unit/integration layers.

Covers PostgreSQL connection semantics, login rate limiting, logout/locale
endpoints, the health check, and the container-based isolated test runner
(parsing both Python and Node summaries, plus the timeout branch).
"""

from __future__ import annotations

from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from tasks import get_task


class _FakePsycopg:
    """Minimal psycopg connection double for PostgresConnection."""

    def __init__(self):
        self.committed = False
        self.rolled_back = False
        self.closed = False
        self.last_sql = None

    def execute(self, sql, params=()):
        self.last_sql = sql
        return self

    def rollback(self):
        self.rolled_back = True

    def commit(self):
        self.committed = True

    def close(self):
        self.closed = True


def test_postgres_connection_rewrites_placeholders_and_commits(isolated_app, monkeypatch):
    import psycopg

    fake = _FakePsycopg()
    monkeypatch.setattr(psycopg, "connect", lambda *a, **kw: fake)
    with isolated_app.PostgresConnection() as conn:
        conn.execute("SELECT * FROM users WHERE id = ?", ("x",))
    assert fake.last_sql == "SELECT * FROM users WHERE id = %s"
    assert fake.committed and not fake.rolled_back and fake.closed


def test_postgres_connection_rolls_back_on_error(isolated_app, monkeypatch):
    import psycopg

    fake = _FakePsycopg()
    monkeypatch.setattr(psycopg, "connect", lambda *a, **kw: fake)
    with pytest.raises(RuntimeError):
        with isolated_app.PostgresConnection():
            raise RuntimeError("boom")
    assert fake.rolled_back and not fake.committed and fake.closed


class _RecordingConn:
    def __init__(self):
        self.statements = []

    def execute(self, sql, params=()):
        self.statements.append(sql)
        return self

    def fetchone(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_setup_postgres_creates_schema_and_interrupts_stale_jobs(isolated_app, monkeypatch):
    conn = _RecordingConn()
    monkeypatch.setattr(isolated_app, "db", lambda: conn)
    isolated_app.setup_postgres()
    joined = " ".join(conn.statements)
    for fragment in (
        "CREATE TABLE IF NOT EXISTS users",
        "CREATE TABLE IF NOT EXISTS auth_sessions",
        "CREATE TABLE IF NOT EXISTS sessions",
        "CREATE TABLE IF NOT EXISTS events",
        "CREATE TABLE IF NOT EXISTS test_jobs",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower",
        "state='interrupted'",
    ):
        assert fragment in joined, fragment


def test_login_rate_limit_blocks_after_max_failures(isolated_app):
    key = "rate-limit-test-key"
    isolated_app.LOGIN_FAILURES[key] = []
    try:
        for _ in range(isolated_app.LOGIN_MAX_FAILURES):
            isolated_app.record_login_failure(key)
        with pytest.raises(HTTPException) as error:
            isolated_app.check_login_rate(key)
        assert error.value.status_code == 429
    finally:
        isolated_app.LOGIN_FAILURES.pop(key, None)


def test_login_key_uses_client_host_and_normalized_username(isolated_app):
    request = MagicMock()
    request.client.host = "10.0.0.5"
    assert isolated_app.login_key(request, "  Alice  ") == "10.0.0.5:alice"


def test_logout_deletes_session_and_clears_cookies(candidate_client):
    client = candidate_client["client"]
    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_update_locale_persists(candidate_client):
    client = candidate_client["client"]
    response = client.put("/api/auth/locale", json={"locale": "en"})
    assert response.status_code == 200
    assert client.get("/api/auth/me").json()["locale"] == "en"


def test_health_reports_sqlite_and_demo(isolated_app):
    data = TestClient(isolated_app.app).get("/api/health").json()
    assert data["ok"] is True
    assert data["database_backend"] == "sqlite"
    assert data["agent_mode"] == "demo"


def test_isolated_tests_runs_python_container_and_parses_summary(isolated_app, monkeypatch):
    task = get_task("backend-decimal-fix")
    files = {path: task["starter"][path] for path in task["editable"]}
    monkeypatch.setattr(isolated_app.shutil, "which", lambda cmd: "/usr/bin/docker")
    monkeypatch.setattr(
        isolated_app.subprocess, "run",
        lambda cmd, **kw: SimpleNamespace(returncode=0, stdout="Ran 3 tests in 0.002s\n\nOK\n", stderr=""),
    )
    result = isolated_app.isolated_tests(task, files)
    assert result["status"] == "passed"
    assert (result["visible_passed"], result["visible_total"]) == (3, 3)
    assert (result["hidden_passed"], result["hidden_total"]) == (3, 3)
    assert (result["passed"], result["total"]) == (6, 6)


def test_isolated_tests_runs_node_container(isolated_app, monkeypatch):
    task = get_task("frontend-todo-reducer")
    files = {path: task["starter"][path] for path in task["editable"]}
    monkeypatch.setattr(isolated_app.shutil, "which", lambda cmd: "/usr/bin/docker")
    monkeypatch.setattr(
        isolated_app.subprocess, "run",
        lambda cmd, **kw: SimpleNamespace(returncode=0, stdout="# tests 2\n# pass 2\n# fail 0\n", stderr=""),
    )
    result = isolated_app.isolated_tests(task, files)
    assert result["status"] == "passed"
    assert (result["visible_passed"], result["visible_total"]) == (2, 2)
    assert (result["hidden_passed"], result["hidden_total"]) == (2, 2)
    assert (result["passed"], result["total"]) == (4, 4)


def test_isolated_tests_reports_timeout(isolated_app, monkeypatch):
    task = get_task("backend-decimal-fix")
    files = {path: task["starter"][path] for path in task["editable"]}
    monkeypatch.setattr(isolated_app.shutil, "which", lambda cmd: "/usr/bin/docker")

    def timeout_run(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 18)

    monkeypatch.setattr(isolated_app.subprocess, "run", timeout_run)
    result = isolated_app.isolated_tests(task, files)
    assert result["status"] == "timeout"
    assert "18" in result["summary"]
    assert (result["passed"], result["total"]) == (0, 0)


def test_isolated_runner_receives_candidate_created_modules(isolated_app, monkeypatch):
    task = isolated_app.get_task("backend-decimal-fix")
    files = dict(task["starter"])
    files["app/pricing.py"] = "def calculate_total(prices, discount_percent=0):\n    return '0.00'\n"
    files["app/helpers/money.py"] = "def cents(value):\n    return round(value * 100)\n"
    seen = {}

    def fake_run(command, **kwargs):
        mount = command[command.index("--mount") + 1]
        workspace = Path(mount.split("src=", 1)[1].split(",dst=", 1)[0])
        seen["helper"] = (workspace / "app/helpers/money.py").read_text(encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="Ran 1 test in 0.001s\n", stderr="")

    monkeypatch.setattr(isolated_app.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(isolated_app.subprocess, "run", fake_run)
    result = isolated_app.isolated_tests(task, files)
    assert result["status"] == "passed"
    assert seen["helper"].startswith("def cents")


def test_cpp_runner_uses_executable_tmpfs_and_parses_native_results(isolated_app, monkeypatch):
    captured = {}

    class Completed:
        returncode = 0
        stdout = "TRACELAB_RESULT 3 3\n"
        stderr = ""

    monkeypatch.setattr(isolated_app.shutil, "which", lambda command: "/usr/bin/docker")
    monkeypatch.setattr(
        isolated_app.subprocess, "run",
        lambda command, **kwargs: captured.setdefault("command", command) and Completed(),
    )
    task = get_task("backend-cpp-unique")
    result = isolated_app.isolated_tests(task, task["starter"])
    assert result["status"] == "passed" and result["passed"] == result["total"] == 6
    assert "--tmpfs=/tmp:rw,nosuid,exec,size=16m" in captured["command"]
    assert "g++" in captured["command"][-1]


class _FakePipe:
    def __init__(self, chunks):
        self._chunks = list(chunks)

    def read(self, _size=-1):
        return self._chunks.pop(0) if self._chunks else b""


class _FakePopen:
    def __init__(self, chunks, returncode=0, timeout=False):
        self.stdout = _FakePipe(chunks)
        self.returncode = returncode
        self._timeout = timeout
        self.killed = False

    def wait(self, timeout=None):
        if self._timeout and not self.killed:
            raise subprocess.TimeoutExpired("docker", timeout or 10)
        return self.returncode

    def kill(self):
        self.killed = True


def test_run_terminal_container_handles_success_timeout_and_output_limit(isolated_app, tmp_path, monkeypatch):
    task = get_task("backend-decimal-fix")
    cleaned = []
    monkeypatch.setattr(isolated_app.subprocess, "run", lambda cmd, **kw: cleaned.append(cmd))

    monkeypatch.setattr(isolated_app.subprocess, "Popen", lambda cmd, **kw: _FakePopen([b"ok\n"], returncode=0))
    ok = isolated_app.run_terminal_container(tmp_path, task, "echo ok", "")
    assert ok == {"cwd": "", "exit_code": 0, "status": "finished", "output": "ok\n"}

    monkeypatch.setattr(isolated_app.subprocess, "Popen", lambda cmd, **kw: _FakePopen([b"partial"], timeout=True))
    timed = isolated_app.run_terminal_container(tmp_path, task, "sleep 30", "app")
    assert timed["status"] == "timeout" and timed["exit_code"] == 124
    assert any("rm" in cmd for cmd in cleaned)

    big_chunk = b"x" * (isolated_app.TERMINAL_MAX_OUTPUT_BYTES + 100)
    monkeypatch.setattr(isolated_app.subprocess, "Popen", lambda cmd, **kw: _FakePopen([big_chunk], returncode=0))
    limited = isolated_app.run_terminal_container(tmp_path, task, "yes", "")
    assert limited["status"] == "output_limit" and limited["exit_code"] == 125
