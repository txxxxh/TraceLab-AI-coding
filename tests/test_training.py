from pathlib import Path
import sys

from fastapi.testclient import TestClient  # noqa: E402
from workers.train_worker import docker_command, safe_snapshot_path, evaluate_job  # noqa: E402


def account(app, role, username, admin=None):
    client = TestClient(app)
    response = client.post("/api/auth/register", json={
        "username": username, "display_name": username, "password": "secret88", "role": role,
    })
    if role == "examiner":
        assert response.status_code == 202, response.text
        assert admin.patch(f"/api/admin/users/{response.json()['id']}", json={"status": "active"}).status_code == 200
        response = client.post("/api/auth/login", json={"username": username, "password": "secret88"})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = client.cookies.get("tracelab_csrf")
    return client


def test_training_job_lifecycle_and_artifact_access(monkeypatch, isolated_app, admin_client):
    app = isolated_app.app
    token = "training-test-token-0123456789abcdef"
    monkeypatch.setenv("TRAIN_WORKER_TOKEN", token)
    examiner = account(app, "examiner", "training_examiner", admin_client)
    candidate = account(app, "candidate", "training_candidate")
    worker = TestClient(app)
    headers = {"Authorization": "Bearer " + token}
    exam = examiner.post("/api/exams", json={"task_id": "research-linear-training",
                                              "duration_minutes": 60}).json()
    assert "training_evaluator" not in candidate.get(f"/api/exams/{exam['exam_code']}/preview").json()["task"]
    session = candidate.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()
    sid = session["id"]
    assert session["task"]["training"]["module"] == "app.train"
    assert "training_evaluator" not in session["task"]
    assert candidate.post(f"/api/sessions/{sid}/training", json={"backend": "cpu"}).status_code == 503
    identity = {"worker_id": "cpu-test-worker", "backend": "cpu"}
    assert worker.post("/api/training/worker/heartbeat", json=identity).status_code == 401
    assert worker.post("/api/training/worker/heartbeat", json=identity,
                       headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert worker.post("/api/training/worker/heartbeat", json=identity, headers=headers).status_code == 200
    started = candidate.post(f"/api/sessions/{sid}/training", json={"backend": "cpu"})
    assert started.status_code == 200, started.text
    job_id = started.json()["id"]
    assert started.json()["revision"] == session["revision"]
    assert candidate.post(f"/api/sessions/{sid}/training", json={"backend": "cpu"}).status_code == 409
    changed = candidate.put(f"/api/sessions/{sid}/file", json={
        "path": "app/train.py", "content": session["files"]["app/train.py"] + "\n# changed after start",
    })
    assert changed.status_code == 200
    claimed = worker.post("/api/training/worker/claim", json=identity, headers=headers).json()["job"]
    assert claimed["id"] == job_id
    assert claimed["snapshot"]["app/train.py"] == session["files"]["app/train.py"]
    assert "verified_metrics.json" in claimed["evaluator"]
    progress = worker.post(f"/api/training/worker/jobs/{job_id}/progress", headers=headers,
                           json={"worker_id": identity["worker_id"], "logs": "epoch 1\n"})
    assert progress.json() == {"cancel": False}
    uploaded = worker.post(f"/api/training/worker/jobs/{job_id}/artifacts/model.json",
                           headers={**headers, "X-Worker-ID": identity["worker_id"]}, content=b'{"weight":2}')
    assert uploaded.status_code == 200, uploaded.text
    finished = worker.post(f"/api/training/worker/jobs/{job_id}/finish", headers=headers,
                           json={"worker_id": identity["worker_id"], "state": "completed",
                                 "metrics": {"mse": 0.1}, "evaluation": {"holdout_mse": 0.001}})
    assert finished.status_code == 200, finished.text
    assert finished.json()["state"] == "completed"
    assert finished.json()["metrics"] == {"mse": 0.1}
    assert finished.json()["evaluation"] == {"holdout_mse": 0.001}
    assert finished.json()["target_passed"] is True
    assert worker.post(f"/api/training/worker/jobs/{job_id}/finish", headers=headers,
                       json={"worker_id": identity["worker_id"], "state": "completed"}).json()["target_passed"] is True
    assert "epoch 1" in finished.json()["logs"]
    artifact = candidate.get(f"/api/sessions/{sid}/training/{job_id}/artifacts/model.json")
    assert artifact.content == b'{"weight":2}'
    assert examiner.get(f"/api/sessions/{sid}/training/{job_id}/artifacts/model.json").status_code == 200
    assert candidate.get(f"/api/sessions/{sid}/training/{job_id}/artifacts/other.json").status_code == 404
    second = candidate.post(f"/api/sessions/{sid}/training", json={"backend": "cpu"}).json()
    cancelled = candidate.post(f"/api/sessions/{sid}/training/{second['id']}/cancel")
    assert cancelled.json()["state"] == "cancelled"
    assert worker.post("/api/training/worker/claim", json=identity, headers=headers).json()["job"] is None
    third = candidate.post(f"/api/sessions/{sid}/training", json={"backend": "cpu"}).json()
    assert worker.post("/api/training/worker/claim", json=identity, headers=headers).json()["job"]["id"] == third["id"]
    candidate.post(f"/api/sessions/{sid}/training/{third['id']}/cancel")
    control = worker.post(f"/api/training/worker/jobs/{third['id']}/progress", headers=headers,
                          json={"worker_id": identity["worker_id"]})
    assert control.json()["cancel"] is True
    forced = worker.post(f"/api/training/worker/jobs/{third['id']}/finish", headers=headers,
                         json={"worker_id": identity["worker_id"], "state": "completed"})
    assert forced.json()["state"] == "cancelled"
    gpu_identity = {"worker_id": "gpu-test-worker", "backend": "gpu"}
    assert worker.post("/api/training/worker/heartbeat", json=gpu_identity, headers=headers).status_code == 200
    gpu_job = candidate.post(f"/api/sessions/{sid}/training", json={"backend": "gpu"}).json()
    assert worker.post("/api/training/worker/claim", json=identity, headers=headers).json()["job"] is None
    assert worker.post("/api/training/worker/claim", json=gpu_identity,
                       headers=headers).json()["job"]["id"] == gpu_job["id"]
    assert worker.post(f"/api/training/worker/jobs/{gpu_job['id']}/finish", headers=headers,
                       json={"worker_id": gpu_identity["worker_id"], "state": "completed",
                             "evaluation": {"holdout_mse": 0.1}}).json()["target_passed"] is False
    fifth = candidate.post(f"/api/sessions/{sid}/training", json={"backend": "cpu"})
    assert fifth.status_code == 200
    candidate.post(f"/api/sessions/{sid}/training/{fifth.json()['id']}/cancel")
    assert candidate.post(f"/api/sessions/{sid}/training", json={"backend": "cpu"}).status_code == 429
    other = account(app, "candidate", "training_other")
    assert other.get(f"/api/sessions/{sid}/training").status_code == 403


def test_worker_docker_command_is_isolated_and_gpu_scoped(tmp_path):
    job = {"id": "a" * 36, "backend": "gpu",
           "config": {"module": "app.train", "max_seconds": 600}}
    command = docker_command(job, tmp_path / "workspace", tmp_path / "output", "pytorch:test", "0")
    assert command[command.index("--gpus") + 1] == "device=0"
    assert "--network=none" in command
    assert "--read-only" in command
    assert "--cap-drop=ALL" in command
    assert command[-4:] == ["python", "-B", "-m", "app.train"]
    assert safe_snapshot_path("app/train.py").as_posix() == "app/train.py"
    for path in ("../secret", "/etc/passwd", "app/../secret", "app\\secret"):
        try:
            safe_snapshot_path(path)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted unsafe path: {path}")


def test_hidden_evaluator_has_separate_mounts(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import workers.train_worker as module

    output = tmp_path / "output"
    output.mkdir()
    (output / "model.json").write_text('{"slope":2,"intercept":1}', encoding="utf-8")
    seen = {}

    def fake_run(command, **kwargs):
        seen["command"] = command
        score_mount = next(item for item in command if item.startswith("type=bind,") and ",dst=/score" in item)
        score_dir = Path(score_mount.split("src=", 1)[1].split(",dst=", 1)[0])
        (score_dir / "verified_metrics.json").write_text('{"holdout_mse":0.0}', encoding="utf-8")
        return SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    result = evaluate_job({"evaluator": "print('evaluate')"}, tmp_path, output, "python:test")
    assert result == {"holdout_mse": 0.0}
    assert "--network=none" in seen["command"]
    assert not any(",dst=/workspace" in item for item in seen["command"])


def test_worker_runs_snapshot_and_uploads_outputs(monkeypatch):
    from types import SimpleNamespace
    import workers.train_worker as module

    uploads = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"cancel": False}

    class FakeClient:
        def post(self, url, **kwargs):
            if "/artifacts/" in url:
                uploads[url.rsplit("/", 1)[-1]] = kwargs["content"].read()
            return FakeResponse()

    def fake_command(job, workspace, output, image, gpu_device, worker_id):
        code = ("from pathlib import Path; import json; "
                f"assert (Path({str(workspace)!r})/'app/train.py').read_text() == 'print(1)'; "
                f"out=Path({str(output)!r}); "
                "(out/'model.json').write_text(json.dumps({'slope':2})); "
                "(out/'metrics.json').write_text(json.dumps({'mse':0.0}))")
        return [sys.executable, "-c", code]

    monkeypatch.setattr(module, "docker_command", fake_command)
    monkeypatch.setattr(module, "evaluate_job", lambda *args: {"holdout_mse": 0.0})
    job = {"id": "b" * 36, "backend": "cpu", "snapshot": {"app/train.py": "print(1)"},
           "config": {"module": "app.train", "max_seconds": 30}}
    state, metrics, evaluation, error = module.run_job(
        FakeClient(), "http://127.0.0.1:8000", {}, "cpu-test", job, "python:test", "0")
    assert (state, metrics, evaluation, error) == ("completed", {"mse": 0.0}, {"holdout_mse": 0.0}, "")
    assert "model.json" in uploads and "metrics.json" in uploads


def test_training_definition_rejects_unsafe_module(isolated_app):
    from copy import deepcopy
    from fastapi import HTTPException
    from app import validate_task_definition
    from tasks.research_linear_training import TASK

    definition = deepcopy(TASK)
    definition["training"]["module"] = "os.system"
    try:
        validate_task_definition(definition)
    except HTTPException as exc:
        assert exc.status_code == 422
    else:
        raise AssertionError("unsafe training module was accepted")


def test_circle_training_worker(monkeypatch, isolated_app):
    """Opt in with CIRCLE_TRAIN_IMAGE and optionally CIRCLE_TRAIN_BACKEND=gpu."""
    import os
    import pytest
    from workers.train_worker import run_job

    image = os.getenv("CIRCLE_TRAIN_IMAGE")
    if not image:
        pytest.skip("requires a local Docker training image")
    backend = os.getenv("CIRCLE_TRAIN_BACKEND", "cpu")
    token = "circle-integration-test-token-0123456789"
    monkeypatch.setenv("TRAIN_WORKER_TOKEN", token)
    app = isolated_app.app
    examiner = account(app, "examiner", "circle_examiner")
    candidate = account(app, "candidate", "circle_candidate")
    exam = examiner.post("/api/exams", json={
        "task_id": "research-circle-training", "duration_minutes": 60,
    }).json()
    session = candidate.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()
    url = f"/api/sessions/{session['id']}"
    path = "app/model.py"
    solution = session["files"][path].replace("x*0, y*0, y*0", "x*x, x*y, y*y")
    assert candidate.put(url + "/file", json={"path": path, "content": solution}).status_code == 200

    worker = TestClient(app)
    headers = {"Authorization": "Bearer " + token}
    identity = {"worker_id": "circle-worker", "backend": backend}
    api = "/api/training/worker"
    assert worker.post(api + "/heartbeat", headers=headers, json=identity).status_code == 200
    started = candidate.post(url + "/training", json={"backend": backend})
    assert started.status_code == 200, started.text
    job = worker.post(api + "/claim", headers=headers, json=identity).json()["job"]
    assert job["id"] == started.json()["id"]
    state, metrics, evaluation, error = run_job(
        worker, "", headers, identity["worker_id"], job, image, os.getenv("TRAIN_GPU_DEVICE", "0"))
    result = worker.post(f"{api}/jobs/{job['id']}/finish", headers=headers, json={
        "worker_id": identity["worker_id"], "state": state, "metrics": metrics, "evaluation": evaluation,
    }).json()
    assert state == "completed", (error, result)
    print(backend, metrics, evaluation)
    assert result["target_passed"] is True
    artifact = candidate.get(f"{url}/training/{job['id']}/artifacts/model.json")
    assert len(artifact.json()["weights"]) == 6
