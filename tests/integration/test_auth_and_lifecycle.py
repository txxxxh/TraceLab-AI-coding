"""Authentication, CSRF, session lifecycle, revision, and version history flows."""

from __future__ import annotations

from contextlib import closing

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
    # HTML 页面路由与登录重定向
    assert guest.get("/login").status_code == 200
    assert guest.get("/", follow_redirects=False).headers["location"] == "/login"
    assert guest.get("/examiner", follow_redirects=False).headers["location"] == "/login"
    assert client.get("/").status_code == 200
    assert client.get("/login", follow_redirects=False).headers["location"] == "/"
    assert examiner.get("/examiner").status_code == 200
    assert examiner.get("/", follow_redirects=False).headers["location"] == "/examiner"
    assert examiner.get("/login", follow_redirects=False).headers["location"] == "/examiner"


def test_csrf_rejects_authenticated_mutation_without_token(candidate_client, isolated_app):
    account = candidate_client["account"]
    unsafe = TestClient(isolated_app.app)
    assert unsafe.post("/api/auth/login", json={"username": account["username"], "password": account["password"]}).status_code == 200
    response = unsafe.put("/api/auth/locale", json={"locale": "en"})
    assert response.status_code == 403
    assert "安全校验" in response.json()["detail"]


def test_lifecycle_and_events(candidate_client, examiner_client):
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
    assert set(submitted) == {"status", "score", "final"}
    submitted = examiner_client["client"].get(f"/api/sessions/{sid}").json()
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


def test_candidate_workspace_can_create_nested_files_and_folders(candidate_client):
    client = candidate_client["client"]
    session = client.post("/api/sessions").json()
    sid = session["id"]
    folder = client.post(f"/api/sessions/{sid}/folders", json={"path": "app/utils"})
    assert folder.status_code == 200
    assert folder.json()["directories"] == ["app/utils"]

    created = client.put(f"/api/sessions/{sid}/file", json={
        "path": "app/utils/money.py", "content": "def cents(value):\n    return round(value * 100)\n",
        "revision": folder.json()["revision"],
    })
    assert created.status_code == 200
    assert created.json()["directories"] == ["app/utils"]
    latest = client.get(f"/api/sessions/{sid}").json()
    assert latest["files"]["app/utils/money.py"].startswith("def cents")
    assert "app/utils" in latest["directories"]

    assert client.put(f"/api/sessions/{sid}/file", json={
        "path": "app/../README.md", "content": "bad",
    }).status_code == 422
    assert client.put(f"/api/sessions/{sid}/file", json={
        "path": "README.md", "content": "overwrite",
    }).status_code == 403
    assert client.post(f"/api/sessions/{sid}/folders", json={"path": "tests/escape"}).status_code == 422


def test_candidate_terminal_uses_visible_snapshot_and_stays_in_workspace(
    monkeypatch, candidate_client, examiner_client, isolated_app,
):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    session = client.post("/api/sessions").json()
    sid = session["id"]
    created = client.put(f"/api/sessions/{sid}/file", json={
        "path": "app/helpers/example.py", "content": "print('candidate file')\n",
    })
    assert created.status_code == 200

    seen = {}

    def fake_container(work, task, command, cwd):
        seen["command"] = command
        seen["cwd"] = cwd
        seen["helper"] = (work / "app/helpers/example.py").read_text(encoding="utf-8")
        seen["hidden"] = (work / "tests/test_hidden.py").exists()
        return {"cwd": cwd, "exit_code": 0, "status": "finished", "output": "example.py\n"}

    monkeypatch.setattr(isolated_app.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(isolated_app, "run_terminal_container", fake_container)

    changed = client.post(f"/api/sessions/{sid}/terminal", json={"command": "cd app"})
    assert changed.status_code == 200 and changed.json()["cwd"] == "app"
    listed = client.post(f"/api/sessions/{sid}/terminal", json={"command": "ls", "cwd": "app/helpers"})
    assert listed.status_code == 200 and listed.json()["output"] == "example.py\n"
    assert seen == {"command": "ls", "cwd": "app/helpers", "helper": "print('candidate file')\n", "hidden": False}
    assert client.post(f"/api/sessions/{sid}/terminal", json={"command": "cd ../../", "cwd": "app"}).status_code == 422
    assert client.post(f"/api/sessions/{sid}/terminal", json={"command": "ls", "cwd": "../"}).status_code == 422
    assert client.post(f"/api/sessions/{sid}/terminal", json={"command": "pwd\nls"}).status_code == 422
    assert examiner.post(f"/api/sessions/{sid}/terminal", json={"command": "ls"}).status_code == 403
    assert any(item["type"] == "terminal_command" for item in client.get(f"/api/sessions/{sid}").json()["events"])


def test_new_registration_rules_and_username_uniqueness(guest_client):
    account = {"username": "Unique_User", "display_name": "同名", "role": "candidate"}
    for password in ("abc1234", "abcdefgh", "12345678", "1234567!", "abcdefg!", "a" * 128 + "1"):
        assert guest_client.post("/api/auth/register", json=dict(account, password=password)).status_code == 422
    account["password"] = "abcdefg1"
    assert guest_client.post("/api/auth/register", json=account).status_code == 200
    for name in ("Unique_User", "unique_USER"):
        duplicate = dict(account, username=name, role="examiner")
        assert guest_client.post("/api/auth/register", json=duplicate).status_code == 409
    other = dict(account, username="Other_User", password="A!" + "1" * 126)
    assert guest_client.post("/api/auth/register", json=other).status_code == 200


def test_legacy_password_login(guest_client, isolated_app):
    salt, digest = isolated_app.password_digest("123456")
    with isolated_app.db() as conn:
        conn.execute("""INSERT INTO users
            (id,username,display_name,password_hash,password_salt,role,created_at,locale)
            VALUES(?,?,?,?,?,?,?,?)""",
            ("legacy-id", "LegacyUser", "旧账号", digest, salt, "candidate", isolated_app.now(), "zh-CN"))
    login = guest_client.post("/api/auth/login", json={"username": "legacyuser", "password": "123456"})
    assert login.status_code == 200
    assert login.json()["username"] == "LegacyUser"


def test_concurrent_registration_same_username(isolated_app):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    ready = Barrier(2)

    def register(name):
        # Avoid starting the application's deadline thread against the temporary database.
        with closing(TestClient(isolated_app.app)) as client:
            ready.wait(timeout=5)
            return client.post("/api/auth/register", json={
                "username": name, "display_name": name, "password": "Strong88", "role": "candidate",
            }).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(register, ["RaceUser", "raceuser"])) == [200, 409]
