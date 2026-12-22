"""Isolated FastAPI fixtures for tests that need a fresh database."""

from __future__ import annotations

import gc
import hashlib
import importlib
import shutil
import tempfile
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FORMAL_DATA = PROJECT_ROOT / "data"


def _tree_digest(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(path for path in root.rglob("*") if path.is_file())
    }


@pytest.fixture(scope="session")
def isolated_app(tmp_path_factory):
    """Import the server once with temporary storage and local dependencies."""
    data_before = _tree_digest(FORMAL_DATA)
    try:
        # Windows sandbox TEMP can exceed Git's path limit for nested session repos.
        with tempfile.TemporaryDirectory(dir=tmp_path_factory.getbasetemp()) as root, pytest.MonkeyPatch.context() as env:
            env.setenv("DATABASE_PATH", str(Path(root) / "exam.db"))
            for name in (
                "DATABASE_URL", "REDIS_URL", "APP_SECRET", "AUTH_SECURE_COOKIE",
                "TEST_MAX_CONCURRENT", "TEST_MAX_QUEUED", "TEST_QUEUE_TIMEOUT",
                "PYTHON_RUNNER_IMAGE", "GCC_RUNNER_IMAGE", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL",
            ):
                env.delenv(name, raising=False)
            with patch("dotenv.load_dotenv", return_value=False):
                server = importlib.import_module("app")
            try:
                which = shutil.which
                with patch.object(shutil, "which", side_effect=lambda cmd, *args, **kwargs:
                                  None if cmd == "docker" else which(cmd, *args, **kwargs)):
                    yield server
            finally:
                # SQLite transactions leave connection objects for GC after request completion.
                gc.collect()
    finally:
        assert _tree_digest(FORMAL_DATA) == data_before, "fixture touched the production data directory"


@pytest.fixture
def guest_client(isolated_app):
    # Keep the background deadline sweeper out of request-level tests.
    with closing(TestClient(isolated_app.app)) as client:
        yield client


@pytest.fixture
def session_factory(candidate_client):
    def create(**payload):
        response = candidate_client["client"].post("/api/sessions", json=payload)
        assert response.status_code == 200, response.text
        return response.json()

    return create


def _new_account(client: TestClient, role: str, admin=None) -> dict:
    suffix = uuid.uuid4().hex[:12]
    account = {
        "username": f"fixture_{role}_{suffix}",
        "display_name": f"Fixture {role} {suffix}",
        "password": "secret88",
        "role": role,
    }
    response = client.post("/api/auth/register", json=account)
    if role == "examiner":
        assert response.status_code == 202, response.text
        approved = admin.patch(f"/api/admin/users/{response.json()['id']}", json={"status": "active"})
        assert approved.status_code == 200, approved.text
        response = client.post("/api/auth/login", json={"username": account["username"], "password": account["password"]})
    assert response.status_code == 200, response.text
    csrf = client.cookies.get("tracelab_csrf")
    assert csrf
    client.headers.update({"X-CSRF-Token": csrf})
    return {"client": client, "account": account, "csrf": csrf}


@pytest.fixture
def candidate_client(isolated_app):
    with closing(TestClient(isolated_app.app)) as client:
        yield _new_account(client, "candidate")


@pytest.fixture
def second_candidate_client(isolated_app):
    with closing(TestClient(isolated_app.app)) as client:
        yield _new_account(client, "candidate")


@pytest.fixture
def admin_client(isolated_app):
    username, password = "fixture_admin", "secret88"
    with isolated_app.db() as conn:
        existing = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
    if not existing:
        isolated_app.bootstrap_admin(username, "Fixture admin", password)
    with closing(TestClient(isolated_app.app)) as client:
        response = client.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        client.headers["X-CSRF-Token"] = client.cookies.get("tracelab_csrf")
        yield client


@pytest.fixture
def examiner_client(isolated_app, admin_client):
    with closing(TestClient(isolated_app.app)) as client:
        yield _new_account(client, "examiner", admin_client)
