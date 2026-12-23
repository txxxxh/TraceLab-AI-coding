import copy
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from fastapi import HTTPException

import expert_runtime as runtime
from tasks import public_task


@pytest.mark.parametrize("key", list(runtime.PROJECTS))
def test_expert_resources(key, isolated_app, tmp_path):
    task = isolated_app.task_for(key)
    validated = isolated_app.validate_task_definition(task)
    assert task["level"] == "专家级" and task["repository"]
    assert "hidden_tests" not in public_task(task)
    assert "checks.zip" not in task["starter"]
    assert "repo/report.md" in task["editable"]
    assert len(task["editable"]) >= 7
    for path, source in task["starter"].items():
        if path.endswith(".py"):
            compile(source, path, "exec")
    assert isolated_app._harness_runtime_config(task) == (runtime.image(task), runtime.COMMAND)
    assert validated["test_command"] == runtime.COMMAND
    isolated_app.materialize_assets(task, tmp_path)
    assert not (tmp_path / "checks.zip").exists()
    with ZipFile(tmp_path / "runtime.zip") as base:
        # No complete copy of an editable file is available from the dependency archive.
        assert not set(base.namelist()).intersection(p.removeprefix("repo/") for p in task["editable"])
    runtime.stage(task, tmp_path, hidden=True)
    with ZipFile(tmp_path / "checks.zip") as cases:
        target = json.loads(task["starter"]["tests/runner.json"])["tests"]
        assert all(f in cases.namelist() for f in target)
    with pytest.raises(HTTPException):
        isolated_app.validate_workspace_path(task, 'repo/conftest.py')


def test_category_listing_and_real_joins(isolated_app, examiner_client, candidate_client):
    staff = examiner_client["client"]
    student = candidate_client["client"]
    listed = staff.get('/api/tasks', params={"level": "专家级"}).json()
    assert {t['id'] for t in listed} == set(runtime.PROJECTS)
    assert all("starter" not in t and "hidden_tests" not in t for t in listed)
    for name in ("expert-marc", "expert-coordinates", "expert-liger"):
        exam = staff.post("/api/exams", json={"task_id": name, "duration_minutes": 480}).json()
        session = student.post("/api/exams/join", json={"exam_code":exam["exam_code"]}).json()
        assert "hidden_tests" not in session["task"]
        assert "checks.zip" not in session["files"]
        assert "tests/run.py" in session["files"]
        sid = session["id"]
        blocked = student.put(f"/api/sessions/{sid}/file", json={"path":"tests/run.py","content":"pass"})
        assert blocked.status_code == 403
        report = student.put(f"/api/sessions/{sid}/file", json={"path":"repo/report.md","content":"draft"})
        assert report.status_code == 200


def test_cannot_forge_expert_resources(isolated_app):
    task = isolated_app.task_for('expert-tracing')
    for changes in [
        dict(id="untrusted"), dict(level="中级"), dict(test_command=["sh", "-c", "true"]),
        dict(hidden_tests="{}"), dict(image="unknown"), dict(repository=False),
    ]:
        with pytest.raises(HTTPException):
            isolated_app.validate_task_definition(dict(task, **changes))
    copy_task = copy.deepcopy(task)
    copy_task['starter']['tests/run.py'] = 'print(1)'
    with pytest.raises(HTTPException):
        isolated_app.validate_task_definition(copy_task)


def test_expert_docker_grade_and_hidden_separation(isolated_app, monkeypatch):
    task = isolated_app.task_for('expert-liger')
    monkeypatch.setattr(isolated_app.shutil, "which", lambda _: "docker")
    calls = []

    def fake(cmd, **kwargs):
        calls.append(cmd)
        mount = next(arg for arg in cmd if 'dst=/workspace' in arg)
        work = Path(mount.split('src=')[1].split(',dst=')[0])
        hidden = cmd[-1] == 'hidden'
        assert (work/'checks.zip').exists() == hidden
        assert (work/'runtime.zip').exists()
        assert kwargs["timeout"] == 180
        assert all(x in cmd for x in ("--memory=4g", "--network=none", "--read-only", "--gpus"))
        total = 11 if hidden else 3
        return SimpleNamespace(returncode=0, stdout=f"EXPERT_RESULT 0 {total} {total}\n", stderr="")

    monkeypatch.setattr(isolated_app.subprocess, "run", fake)
    assert isolated_app.isolated_tests(task, task["starter"])["passed"] == 14
    assert len(calls) == 2
    assert "--gpus" not in runtime.sandbox_limits(runtime.PROJECTS['expert-marc'], '')
    assert runtime.result("EXPERT_RESULT 0 1 1", 0, 11)["status"] == "failed"
    assert runtime.result("EXPERT_RESULT 2 0 0", 2, 11)["passed"] == 0


def test_timeout_removes_only_named_container(isolated_app, monkeypatch):
    task = isolated_app.task_for('backend-config-parse')
    monkeypatch.setattr(isolated_app.shutil, "which", lambda _: "docker")
    calls = []

    def fake(cmd, **kwargs):
        calls.append(cmd)
        if cmd[1] == "run":
            assert kwargs["timeout"] == 18 and "--memory=128m" in cmd
            raise subprocess.TimeoutExpired(cmd, 18)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(isolated_app.subprocess, "run", fake)
    result = isolated_app.isolated_tests(task, task['starter'])
    assert result["status"] == "timeout" and len(calls) == 2
    assert calls[1] == ["docker", "rm", "-f", calls[0][calls[0].index("--name")+1]]
