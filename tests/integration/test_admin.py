import sqlite3
import uuid
from fastapi.testclient import TestClient

from admin_access import migrate_sqlite_users


def register(client, role):
    account = {"username": "admin_test_" + uuid.uuid4().hex[:12], "display_name": "测试用户",
               "password": "secret88", "role": role}
    return account, client.post("/api/auth/register", json=account)


def login(client, account):
    result = client.post("/api/auth/login", json={"username": account["username"], "password": account["password"]})
    if result.status_code == 200:
        client.headers["X-CSRF-Token"] = client.cookies.get("tracelab_csrf")
    return result


def test_examiner_approval_and_role_permissions(isolated_app, admin_client, candidate_client):
    client = TestClient(isolated_app.app)
    account, registered = register(client, "examiner")
    assert registered.status_code == 202
    assert registered.json()["status"] == "pending"
    uid = registered.json()["id"]
    assert not client.cookies.get("tracelab_auth")
    assert login(client, account).status_code == 403
    assert client.get("/api/admin/users").status_code == 401
    assert candidate_client["client"].get("/api/admin/users").status_code == 403
    assert candidate_client["client"].patch(f"/api/admin/users/{uid}", json={"status": "active"}).status_code == 403
    assert admin_client.patch(f"/api/admin/users/{uid}", json={"status": "active", "permissions": ["manage_tasks"]}).status_code == 200
    assert login(client, account).json()["redirect"] == "/examiner"
    assert client.get("/api/admin/tasks").status_code == 200
    assert client.get("/api/admin/users").status_code == 403
    assert client.get("/api/sessions").status_code == 403
    assert client.post("/api/exams", json={"task_id": "backend-git-objects"}).status_code == 403
    assert client.get("/api/candidates").status_code == 403
    assert admin_client.patch(f"/api/admin/users/{uid}", json={"permissions": ["manage_exams"]}).status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert login(client, account).status_code == 200
    assert client.get("/api/admin/tasks").status_code == 403
    assert client.get("/api/sessions").status_code == 200
    assert client.get("/api/candidates").status_code == 403
    eligible = client.get("/api/candidates/eligible")
    assert eligible.status_code == 200 and all(set(row) == {"id", "username", "display_name"} for row in eligible.json())


def test_admin_account_management_and_audit(isolated_app, admin_client):
    client = TestClient(isolated_app.app)
    account, registered = register(client, "candidate")
    assert registered.status_code == 200
    uid = registered.json()["id"]
    assert admin_client.get("/admin").status_code == 200
    assert admin_client.get("/", follow_redirects=False).headers["location"] == "/admin"
    assert admin_client.patch(f"/api/admin/users/{uid}", json={"status": "disabled"}).status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert login(client, account).status_code == 403
    assert admin_client.patch(f"/api/admin/users/{uid}", json={"status": "active"}).status_code == 200
    assert admin_client.post(f"/api/admin/users/{uid}/reset-password", json={"password": "newpass99"}).status_code == 200
    assert login(client, account).status_code == 401
    account["password"] = "newpass99"
    assert login(client, account).status_code == 200
    assert admin_client.patch(f"/api/admin/users/{uid}", json={"role": "admin"}).status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert login(client, account).json()["redirect"] == "/admin"
    assert client.get("/api/admin/users").status_code == 200
    assert client.patch(f"/api/admin/users/{uid}", json={"status": "disabled"}).status_code == 409
    assert admin_client.patch(f"/api/admin/users/{uid}", json={"role": "candidate"}).status_code == 200
    audit = admin_client.get("/api/admin/audit").json()
    assert any(row["action"] == "password_reset" and row["target_id"] == uid for row in audit)
    assert "newpass99" not in str(audit)
    assert "password_hash" not in str(admin_client.get("/api/admin/users").json())
    _, attempt = register(TestClient(isolated_app.app), "admin")
    assert attempt.status_code == 422


def test_admin_global_exam_control_and_task_restore(admin_client, examiner_client, candidate_client):
    examiner = examiner_client["client"]
    exam = examiner.post("/api/exams", json={"task_id": "backend-git-objects"}).json()
    sid = exam["id"]
    assert any(row["id"] == sid for row in admin_client.get("/api/sessions").json())
    assert admin_client.post(f"/api/exams/{sid}/control", json={"action": "revoke"}).status_code == 200
    assert admin_client.get("/api/admin/tasks").status_code == 200
    try:
        assert admin_client.post("/api/admin/tasks/backend-git-objects/archive").status_code == 200
        archived = next(row for row in admin_client.get("/api/admin/tasks").json() if row["id"] == "backend-git-objects")
        assert not archived["active"]
        assert candidate_client["client"].post("/api/admin/tasks/backend-git-objects/restore").status_code == 403
    finally:
        assert admin_client.post("/api/admin/tasks/backend-git-objects/restore").status_code == 200


def test_sqlite_migration_keeps_users_and_sessions():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE users (id TEXT PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE,
        display_name TEXT, password_hash TEXT, password_salt TEXT, role TEXT CHECK(role IN ('candidate','examiner')),
        created_at TEXT, locale TEXT)""")
    conn.execute("INSERT INTO users VALUES('u','old','old','hash','salt','examiner','now','en')")
    conn.execute("CREATE TABLE auth_sessions (token_hash TEXT, user_id TEXT REFERENCES users(id))")
    conn.execute("INSERT INTO auth_sessions VALUES('token','u')")
    migrate_sqlite_users(conn)
    migrate_sqlite_users(conn)
    row = conn.execute("SELECT * FROM users WHERE id='u'").fetchone()
    assert row["status"] == "active" and row["locale"] == "en" and row["password_hash"] == "hash"
    assert conn.execute("SELECT user_id FROM auth_sessions").fetchone()[0] == "u"
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    conn.execute("UPDATE users SET role='admin' WHERE id='u'")
    conn.close()
