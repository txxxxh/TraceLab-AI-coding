import subprocess
from types import SimpleNamespace

import pytest

from tasks import TASKS


PROJECTS = [task for task in TASKS if task["id"].startswith("course-")]


def test_coursework_in_formal_catalog_only(examiner_client, isolated_app):
    client = examiner_client["client"]
    expected = {t["id"] for t in PROJECTS}
    assert len(expected) == len(PROJECTS) >= 16
    formal = client.get("/api/tasks", params={"level": "高级"}).json()
    assert expected <= {t["id"] for t in formal}
    assert all("hidden_tests" not in task for task in formal)
    assert expected.isdisjoint(t["id"] for t in isolated_app.task_catalog(mock=True))


@pytest.mark.parametrize("task", PROJECTS, ids=lambda t: t["id"])
def test_project_can_be_assigned(task, isolated_app, examiner_client, candidate_client):
    isolated_app.validate_task_definition(task)
    exam = examiner_client["client"].post("/api/exams", json={
        "task_id": task["id"], "duration_minutes": task["duration_minutes"],
    }).json()
    candidate = candidate_client["client"]
    session = candidate.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()
    assert not session["is_mock"]
    assert session["task"]["id"] == task["id"]
    assert session["files"] == task["starter"]
    assert "hidden_tests" not in session["task"]
    assert task["hidden_test_count"] == 7
    assert task["hidden_tests"] not in session["files"].values()
    if task["runtime"] == "python":
        compile(task["hidden_tests"], "test_hidden.py", "exec")
        for name, source in session["files"].items():
            if name.endswith(".py"):
                compile(source, name, "exec")


@pytest.mark.parametrize("timeout", [True, False])
def test_hidden_failure_never_exposes_reference_or_counts_as_success(isolated_app, monkeypatch, timeout):
    task = next(t for t in PROJECTS if t["runtime"] == "python")
    def run(cmd, **kwargs):
        if "test_hidden.py" in cmd:
            if timeout:
                raise subprocess.TimeoutExpired(cmd, 18)
            return SimpleNamespace(returncode=1, stdout="secret fixture", stderr="Ran 7 tests in 0.1s\nFAILED (failures=1)")
        return SimpleNamespace(returncode=0, stdout="public trace", stderr="Ran 3 tests in 0.1s\nOK")

    monkeypatch.setattr(isolated_app.shutil, "which", lambda name: "/usr/bin/docker")
    monkeypatch.setattr(isolated_app.subprocess, "run", run)
    result = isolated_app.isolated_tests(task, task["starter"])
    assert result["status"] == "failed"
    assert result["hidden_total"] == 7
    assert result["passed"] == (3 if timeout else 9)
    assert "secret fixture" not in result["output"]
    assert "public trace" in result["output"]
