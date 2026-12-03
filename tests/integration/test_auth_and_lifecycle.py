"""Authentication, CSRF, session lifecycle, revision, and version history flows."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_auth_errors_and_role_isolation(candidate_client, examiner_client, isolated_app):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    guest = TestClient(isolated_app.app)
    assert guest.post("/api/auth/login", json={"username": "missing", "password": "secret88"}).json()["detail"] == "账号不存在，请先注册"
    wrong = guest.post("/api/auth/login", json={"username": candidate_client["account"]["username"], "password": "wrong-password"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "用户名或密码错误"
    assert client.get("/examiner", follow_redirects=False).headers["location"] == "/"
    assert client.get("/api/sessions").status_code == 403
    assert examiner.post("/api/sessions").status_code == 403


def test_csrf_rejects_authenticated_mutation_without_token(candidate_client, isolated_app):
    account = candidate_client["account"]
    unsafe = TestClient(isolated_app.app)
    assert unsafe.post("/api/auth/login", json={"username": account["username"], "password": account["password"]}).status_code == 200
    response = unsafe.put("/api/auth/locale", json={"locale": "en"})
    assert response.status_code == 403
    assert "安全校验" in response.json()["detail"]


def test_lifecycle_and_events(candidate_client):
    client = candidate_client["client"]
    data = client.post("/api/sessions").json()
    sid = data["id"]
    assert data["status"] == "active"
    assert client.put(f"/api/sessions/{sid}/file", json={"path": "README.md", "content": "no"}).status_code == 403
    assert client.put(f"/api/sessions/{sid}/file", json={"path": "app/pricing.py", "content": "def calculate_total(prices, discount_percent=0):\n    return '0.00'\n"}).status_code == 200
    assert client.put(f"/api/sessions/{sid}/notes", json={"text": "我通过检查浮点数和 round 的规则判断这里可能存在精度与边界校验问题。"}).status_code == 200
    answer = client.post(f"/api/sessions/{sid}/agent", json={"prompt": "怎么定位精度错误？"}).json()
    assert answer["mode"] == "demo"
    test_result = client.post(f"/api/sessions/{sid}/tests").json()
    assert test_result["status"] in ("structural", "failed", "passed", "runner_error")
    submitted = client.post(f"/api/sessions/{sid}/submit").json()
    assert submitted["status"] == "submitted"
    assert submitted["audit_integrity"] is True
    assert submitted["submission_integrity"] is True
    assert submitted["submission"]["score"]["quality"] is None
    assert len(submitted["events"]) >= 6
    assert client.put(f"/api/sessions/{sid}/notes", json={"text": "x"}).status_code == 409


def test_examiner_lists_named_sessions_and_reads_live_state(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    display_name = candidate_client["account"]["display_name"]
    created = client.post("/api/sessions", json={"candidate_name": "张同学"})
    assert created.status_code == 200
    sid = created.json()["id"]
    assert created.json()["candidate_name"] == display_name
    assert client.put(f"/api/sessions/{sid}/notes", json={"text": "正在分析边界条件"}).status_code == 200
    sessions = examiner.get("/api/sessions").json()
    summary = next(item for item in sessions if item["id"] == sid)
    assert summary["candidate_name"] == display_name
    assert summary["status"] == "active"
    assert summary["event_count"] >= 2
    assert examiner.get(f"/api/sessions/{sid}").json()["notes"] == "正在分析边界条件"


def test_session_git_history_keeps_previous_code_versions(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    created = client.post("/api/sessions").json()
    sid = created["id"]
    path = created["task"]["editable"][0]
    original = created["files"][path]
    changed = original + "\n# history marker\n"
    assert client.put(f"/api/sessions/{sid}/file", json={"path": path, "content": changed}).status_code == 200
    versions = client.get(f"/api/sessions/{sid}/versions").json()
    assert len(versions) == 2
    previous = client.get(f"/api/sessions/{sid}/versions/{versions[-1]['commit']}", params={"path": path})
    assert previous.status_code == 200
    assert previous.json()["content"] == original
    assert examiner.get(f"/api/sessions/{sid}/versions").status_code == 200


def test_p0_optimistic_revision_and_backup(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    session = client.post("/api/sessions").json()
    path = session["task"]["editable"][0]
    first = client.put(f"/api/sessions/{session['id']}/file", json={
        "path": path, "content": session["files"][path] + "\n# revision one", "revision": 0,
    })
    assert first.status_code == 200 and first.json()["revision"] == 1
    conflict = client.put(f"/api/sessions/{session['id']}/file", json={
        "path": path, "content": "stale", "revision": 0,
    })
    assert conflict.status_code == 409
    backup = examiner.post("/api/admin/backup")
    assert backup.status_code == 200 and backup.json()["bytes"] > 0

