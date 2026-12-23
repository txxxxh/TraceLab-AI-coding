"""Account roles, approval state and examiner permission policy."""

import json


EXAMINER_PERMISSIONS = {
    "manage_exams": "创建及控制考试",
    "grade_exams": "查看考试与人工评分",
    "manage_tasks": "创建、编辑及归档题目",
    "view_candidates": "查看考生档案",
    "backup": "创建数据备份",
}


def permissions_for(user):
    if user["role"] == "admin":
        return list(EXAMINER_PERMISSIONS)
    if user["role"] != "examiner":
        return []
    # Legacy approved examiners retain their established access until assigned a policy.
    raw = user["permissions"]
    if raw is None:
        return list(EXAMINER_PERMISSIONS)
    return [name for name in json.loads(raw) if name in EXAMINER_PERMISSIONS]


def can(user, *permissions):
    return user["status"] == "active" and any(name in permissions_for(user) for name in permissions)


def home_for(role):
    return {"admin": "/admin", "examiner": "/examiner", "candidate": "/"}[role]


def migrate_sqlite_users(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
    definition = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()["sql"]
    if "'admin'" not in definition:
        # SQLite cannot extend a CHECK constraint in place. All related rows keep their original IDs.
        conn.execute("SAVEPOINT migrate_users")
        try:
            conn.execute("""CREATE TABLE users_admin_upgrade (
                id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL, password_hash TEXT NOT NULL, password_salt TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('candidate','examiner','admin')),
                created_at TEXT NOT NULL, locale TEXT NOT NULL DEFAULT 'zh-CN',
                status TEXT NOT NULL DEFAULT 'active', permissions TEXT)""")
            conn.execute("""INSERT INTO users_admin_upgrade
                (id,username,display_name,password_hash,password_salt,role,created_at,locale)
                SELECT id,username,display_name,password_hash,password_salt,role,created_at,locale FROM users""")
            conn.execute("DROP TABLE users")
            conn.execute("ALTER TABLE users_admin_upgrade RENAME TO users")
            conn.execute("RELEASE migrate_users")
        except Exception:
            conn.execute("ROLLBACK TO migrate_users")
            conn.execute("RELEASE migrate_users")
            raise
    else:
        if "status" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
        if "permissions" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN permissions TEXT")


def migrate_postgres_users(conn):
    conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active'")
    conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS permissions TEXT")
    conn.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check")
    conn.execute("ALTER TABLE users ADD CONSTRAINT users_role_check CHECK(role IN ('candidate','examiner','admin'))")


def create_audit_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS admin_audit (
        id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, target_id TEXT NOT NULL,
        action TEXT NOT NULL, at TEXT NOT NULL, detail TEXT NOT NULL)""")
