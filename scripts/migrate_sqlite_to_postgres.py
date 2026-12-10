"""一次性把现有 SQLite 数据复制到 DATABASE_URL 指向的 PostgreSQL。"""
import os
import sqlite3
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")
source_path = Path(os.getenv("DATABASE_PATH", ROOT / "data" / "exam.db"))
target_url = os.getenv("DATABASE_URL", "").strip()
if not target_url.startswith(("postgresql://", "postgres://")):
    raise SystemExit("请先在 .env 配置 PostgreSQL DATABASE_URL")

# Importing app creates/updates the target schema using the same production definitions.
import app  # noqa: E402,F401

tables = ("users", "auth_sessions", "question_tasks", "question_task_versions",
          "sessions", "events", "test_jobs")
source = sqlite3.connect(source_path)
source.row_factory = sqlite3.Row
with psycopg.connect(target_url) as target:
    for table in tables:
        exists = source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        if not exists:
            continue
        rows = source.execute(f"SELECT * FROM {table}").fetchall()
        if not rows:
            continue
        columns = rows[0].keys()
        placeholders = ",".join("%s" for _ in columns)
        names = ",".join(columns)
        updates = ",".join(f"{name}=EXCLUDED.{name}" for name in columns if name not in ("id", "token_hash", "session_id"))
        if table == "auth_sessions":
            key = "token_hash"
        elif table == "test_jobs":
            key = "session_id"
        elif table == "question_tasks":
            key = "task_id"
        elif table == "question_task_versions":
            key = "task_id,version"
        else:
            key = "id"
        query = f"INSERT INTO {table} ({names}) VALUES ({placeholders}) ON CONFLICT ({key}) DO UPDATE SET {updates}"
        with target.cursor() as cursor:
            cursor.executemany(query, [tuple(row[name] for name in columns) for row in rows])
        print(f"{table}: {len(rows)} rows")
    target.execute("""SELECT setval(pg_get_serial_sequence('events','id'),
        COALESCE((SELECT MAX(id) FROM events), 1), (SELECT COUNT(*) > 0 FROM events))""")
source.close()
print("迁移完成。请保留原 SQLite 文件，确认无误后再归档。")
