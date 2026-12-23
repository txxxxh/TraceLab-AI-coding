import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient

import ssh_pool


def settings():
    return dict(alias="demo", host="node.example.org", port=2222, username="trainer",
                fingerprint="SHA256:"+"A"*43, backend="gpu", device=1,
                image="runner:test", password="test-only-not-a-real-password")


def test_ssh_pinning_precedes_authentication(monkeypatch):
    import paramiko

    class FakeClient:
        def set_missing_host_key_policy(self, policy):
            self.policy = policy

        def connect(self, *args, **kwargs):
            assert not kwargs["allow_agent"] and not kwargs["look_for_keys"]
            self.policy.missing_host_key(self, "node", io.BytesIO())
            pytest.fail("untrusted host accepted")

        def close(self):
            pass

    monkeypatch.setattr(paramiko, "SSHClient", FakeClient)
    monkeypatch.setattr(ssh_pool, "fingerprint", lambda key: "SHA256:"+"B"*43)
    with pytest.raises(ssh_pool.ConnectionErrorSafe, match="指纹"):
        ssh_pool.connect(ssh_pool.Connection(**settings()))


def test_ssh_scoped_upload_and_progress():
    node = ssh_pool.Node(ssh_pool.Connection(**settings()))
    messages = iter([{"op": "progress", "logs": "epoch 1", "worker_id": "other"},
                     {"op": "artifact", "name": "model.json", "size": 3},
                     {"op": "finish", "state": "completed", "evaluation": {}, "metrics": {}, "error": ""}])
    node.read = lambda: next(messages)
    node.reader = io.BytesIO(b"123")
    node.channel = type("Channel", (), {"sendall": lambda self, data: None})()
    calls = []

    def request(req):
        calls.append(req.url.path)
        if req.url.path.endswith("model.json"):
            assert req.read() == b"123" and req.headers["X-Worker-ID"] == node.id
        else:
            assert json.loads(req.read())["worker_id"] == node.id
        return httpx.Response(200, json={"cancel": False})

    with httpx.Client(transport=httpx.MockTransport(request), base_url="http://localhost") as api:
        node.execute(api, {"id": "job-a"})
        assert calls == ["/api/training/worker/jobs/job-a/"+path
                         for path in ("progress", "artifacts/model.json", "finish")]
        node.read = lambda: dict(op="artifact", name="../escape", size=1)
        with pytest.raises(ValueError, match="artifact"):
            node.execute(api, {"id": "job-a"})
    with pytest.raises(EOFError):
        list(ssh_pool.chunks(io.BytesIO(b"short"), 12))


def test_ssh_permissions_and_isolated_dispatch(isolated_app, examiner_client, candidate_client, monkeypatch):
    admin, student = examiner_client["client"], candidate_client["client"]
    token = "test-only-worker-token-0123456789abcdef"
    monkeypatch.setenv("TRAIN_WORKER_TOKEN", token)
    monkeypatch.delenv("TRAIN_SSH_ADMIN_IDS", raising=False)
    path = "/api/admin/ssh"
    assert admin.get(path).status_code == 403
    uid = admin.get("/api/auth/me").json()["id"]
    monkeypatch.setenv("TRAIN_SSH_ADMIN_IDS", uid)
    assert admin.get("/api/auth/me").json()["ssh_admin"]
    assert admin.get("/ssh").status_code == 200
    assert student.get(path).status_code == 403
    assert student.post(path, json=settings()).status_code == 403
    bad = admin.post(path, json=dict(settings(), host="localhost; bad"))
    assert bad.status_code == 422 and settings()["password"] not in bad.text
    monkeypatch.setattr(ssh_pool.Node, "open", lambda self, config: setattr(self, "status", "idle"))
    monkeypatch.setattr(ssh_pool.Node, "serve", lambda *args: None)
    added = admin.post(path, json=settings())
    assert added.status_code == 200
    assert settings()["password"] not in added.text + admin.get(path).text
    assert admin.post(path, json=settings()).status_code == 409
    node = added.json()["id"]
    worker = TestClient(isolated_app.app)

    def post(op, wid):
        r = worker.post("/api/training/worker/"+op, headers={"Authorization": "Bearer "+token},
                        json=dict(worker_id=wid, backend="gpu"))
        assert r.status_code == 200
        return r.json()

    def exam(task):
        code = admin.post("/api/exams", json={"task_id": task}).json()["exam_code"]
        sid = student.post("/api/exams/join", json={"exam_code": code}).json()["id"]
        return f"/api/sessions/{sid}/training"

    post("heartbeat", node)
    api = exam("research-circle-training")
    assert settings()["host"] not in student.get(api).text
    assert student.get(api).json()["available_backends"] == []
    assert student.post(api, json={"backend": "gpu"}).status_code == 503
    assert student.get(exam("qwen-multiarith")).json()["ssh_nodes"] == []
    post("heartbeat", "regular")
    direct = student.post(api, json={"backend": "gpu"}).json()
    assert post("claim", node)["job"] is None
    student.post(api+"/"+direct["id"]+"/cancel").raise_for_status()
    job = student.post(api, json={"backend": "gpu", "ssh_node": node}).json()
    assert job["ssh_alias"] == "demo"
    assert post("claim", "regular")["job"] is None
    assert admin.delete(path+"/"+node).status_code == 409
    assert post("claim", node)["job"]["id"] == job["id"]
    worker.post("/api/training/worker/jobs/"+job["id"]+"/finish",
                headers={"Authorization": "Bearer "+token},
                json=dict(worker_id=node, state="completed")).raise_for_status()
    assert admin.delete(path+"/"+node).status_code == 200
    assert student.get(api).json()["ssh_nodes"] == []
