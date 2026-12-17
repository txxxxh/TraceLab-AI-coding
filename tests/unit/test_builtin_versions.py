import sqlite3


def test_builtin_task_update_creates_version_without_overwriting_examiner_edit(monkeypatch, isolated_app):
    server = isolated_app
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE question_tasks (
        task_id TEXT PRIMARY KEY, current_version INTEGER, active INTEGER,
        created_at TEXT, updated_at TEXT)""")
    conn.execute("""CREATE TABLE question_task_versions (
        task_id TEXT, version INTEGER, definition TEXT, created_at TEXT,
        created_by_user_id TEXT, PRIMARY KEY(task_id, version))""")
    original = {"id": "built-in-example", "title": "First"}
    monkeypatch.setattr(server, "TASKS", [original])
    server.seed_task_bank(conn)
    conn.execute("UPDATE question_tasks SET active=0 WHERE task_id=?", (original["id"],))
    revised = {**original, "title": "Second"}
    monkeypatch.setattr(server, "TASKS", [revised])
    server.seed_task_bank(conn)
    server.seed_task_bank(conn)
    row = conn.execute("SELECT current_version,active FROM question_tasks").fetchone()
    assert (row["current_version"], row["active"]) == (2, 0)
    assert conn.execute("SELECT COUNT(*) FROM question_task_versions").fetchone()[0] == 2
    conn.execute("""INSERT INTO question_task_versions VALUES(?,?,?,?,?)""",
                 (original["id"], 3, '{"title":"Examiner"}', "now", "examiner-id"))
    conn.execute("UPDATE question_tasks SET current_version=3 WHERE task_id=?", (original["id"],))
    monkeypatch.setattr(server, "TASKS", [{**original, "title": "Third"}])
    server.seed_task_bank(conn)
    assert conn.execute("SELECT current_version FROM question_tasks").fetchone()[0] == 3
    conn.close()
