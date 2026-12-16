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
    exam = (
        examiner_client["client"]
        .post(
            "/api/exams",
            json={
                "task_id": task["id"],
                "duration_minutes": task["duration_minutes"],
            },
        )
        .json()
    )
    candidate = candidate_client["client"]
    session = candidate.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()
    assert not session["is_mock"]
    assert session["task"]["id"] == task["id"]
    assert session["files"] == task["starter"]
    assert "hidden_tests" not in session["task"]
    assert task["hidden_test_count"] == 8
    assert len(session["files"]) >= 7
    assert not {"app/solution.py", "src/solution.cpp", "src/solution.js"} & session["files"].keys()
    assert task["repository"] and len(task["editable"]) >= 2
    for path in task["editable"][:2]:
        original = session["files"][path]
        response = candidate.put(
            f"/api/sessions/{session['id']}/file", json={"path": path, "content": original + "\n"}
        )
        assert response.status_code == 200, response.text
    diff = candidate.get(f"/api/sessions/{session['id']}").json()["diff"]
    assert all(path in diff for path in task["editable"][:2])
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
            return SimpleNamespace(
                returncode=1, stdout="secret fixture", stderr="Ran 8 tests in 0.1s\nFAILED (failures=1)"
            )
        return SimpleNamespace(returncode=0, stdout="public trace", stderr="Ran 4 tests in 0.1s\nOK")

    monkeypatch.setattr(isolated_app.shutil, "which", lambda name: "/usr/bin/docker")
    monkeypatch.setattr(isolated_app.subprocess, "run", run)
    result = isolated_app.isolated_tests(task, task["starter"])
    assert result["status"] == "failed"
    assert result["hidden_total"] == 8
    assert result["passed"] == (4 if timeout else 11)
    assert "secret fixture" not in result["output"]
    assert "public trace" in result["output"]


def test_database_workspace_with_cross_directory_agent_edits(isolated_app, tmp_path):
    from harness import HarnessRunner, ScriptedModelController, RunStatus

    task = isolated_app.task_for("course-buffer-pool")
    files = task["starter"]
    assert len(files) > 300
    assert "repo/TDB-main/CMakeLists.txt" in files
    assert "repo/db_lab5/log_manager.cpp" in files
    paths = [
        "repo/TDB-main/src/server/storage_engine/buffer/frame_manager.cpp",
        "repo/TDB-main/src/server/include/storage_engine/buffer/frame_manager.h",
    ]
    for path in paths:
        assert path in task["editable"]
        f = tmp_path / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(files[path], encoding="utf8")
    actions = [{"action": "search_files", "arguments": {"query": "FrameManager"}}]
    for path in paths:
        actions.append(
            {"action": "write_file", "arguments": {"path": path, "content": files[path] + "\n// change\n"}}
        )
    actions.append({"action": "finish_task"})
    runner = HarnessRunner(
        tmp_path,
        ScriptedModelController(actions),
        write_validator=lambda p: isolated_app._validate_agent_write_path(task, p),
    )
    runner.run()
    assert runner.status == RunStatus.COMPLETED
    assert runner.changed_files == paths
    for bad in [
        "repo/../tests/public.cpp",
        "tests/public.cpp",
        "repo/replay.h",
        "repo/TDB-main/test/data.txt",
    ]:
        with pytest.raises(ValueError):
            isolated_app._validate_agent_write_path(task, bad)


def test_project_assets_authorization_and_contents(
    isolated_app, candidate_client, second_candidate_client, examiner_client, tmp_path
):
    import hashlib

    exam = examiner_client["client"].post("/api/exams", json={"task_id": "course-platform"}).json()
    owner = candidate_client["client"]
    session = owner.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()
    path, (digest, size) = next(iter(session["task"]["assets"].items()))
    route = f"/api/sessions/{session['id']}/asset"
    assert second_candidate_client["client"].get(route, params={"path": path}).status_code == 403
    assert owner.get(route, params={"path": "../.env"}).status_code == 404
    target = isolated_app.ROOT / "courseware" / "assets" / digest
    if target.is_file():
        response = owner.get(route, params={"path": path})
        assert response.is_success and len(response.content) == size
        assert hashlib.sha256(response.content).hexdigest() == digest
        isolated_app.materialize_assets(session["task"], tmp_path)
        assert (tmp_path / path).read_bytes() == response.content
    assert (
        owner.put(route.removesuffix("asset") + "file", json={"path": path, "content": "replace"}).status_code
        == 403
    )


def test_missing_cpp_image_is_not_a_failed_submission(isolated_app, monkeypatch):
    task = next(t for t in PROJECTS if t["runtime"] == "cpp")
    monkeypatch.setattr(isolated_app.shutil, "which", lambda name: "/usr/bin/docker")
    monkeypatch.setattr(isolated_app.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=125, stdout="", stderr="docker: Error response from daemon: No such image: gcc"))
    result = isolated_app.isolated_tests(task, task["starter"])
    assert result["status"] == "runner_error"
    assert result["passed"] is None and result["total"] is None
