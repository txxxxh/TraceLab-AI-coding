"""TraceLab AI Coding exam platform with SQLite/PostgreSQL and Redis fallback."""
import ast
from functools import lru_cache
import asyncio
import hashlib
import hmac
import difflib
from typing import Literal
import json
import math
import os
import queue
import re
import secrets
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from dotenv import load_dotenv

import model_manager
from tasks import TASKS, get_task, public_task, recommend_tasks
from harness import HarnessEvent, HarnessRunner, RunStatus, ScriptedModelController, TERMINAL_STATES
import expert_runtime
from admin_access import (EXAMINER_PERMISSIONS, can, create_audit_table, home_for,
                          migrate_postgres_users, migrate_sqlite_users, permissions_for)

ROOT = Path(__file__).resolve().parent
# Read secrets from .env in the project root. Host environment wins if already set.
load_dotenv(dotenv_path=ROOT / ".env", override=False)
DEFAULT_LLM_MODEL = "qwen-flash"
DEFAULT_LLM_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def env_llm_settings():
    """Never include the key itself in API responses, events or logs."""
    return {
        "api_key": os.getenv("LLM_API_KEY", "").strip(),
        "model": os.getenv("LLM_MODEL", DEFAULT_LLM_MODEL).strip() or DEFAULT_LLM_MODEL,
        "base_url": os.getenv("LLM_BASE_URL", DEFAULT_LLM_BASE_URL).strip().rstrip("/"),
    }


def llm_settings():
    return model_profiles.active() or env_llm_settings()


def agent_status():
    settings = llm_settings()
    live = bool(settings["api_key"])
    return {"agent_mode": "live" if live else "demo", "agent_model": settings["model"] if live else None}


def agent_mode():
    return "live" if llm_settings()["api_key"] else "demo"


DB_PATH = Path(os.getenv("DATABASE_PATH", str(ROOT / "data" / "exam.db")))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USING_POSTGRES = DATABASE_URL.startswith(("postgresql://", "postgres://"))
REDIS_URL = os.getenv("REDIS_URL", "").strip()
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
REPO_ROOT = DB_PATH.parent / "session_repos"
REPO_ROOT.mkdir(parents=True, exist_ok=True)


def load_app_secret():
    configured = os.getenv("APP_SECRET", "").strip()
    if configured:
        return configured.encode()
    secret_file = DB_PATH.parent / ".app_secret"
    if not secret_file.exists():
        secret_file.write_text(secrets.token_hex(32), encoding="utf-8")
        secret_file.chmod(0o600)
    return secret_file.read_text(encoding="utf-8").strip().encode()


APP_SECRET = load_app_secret()

app = FastAPI(title="TraceLab - AI Coding Exam MVP", version="0.2.0")
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
    return response

TEST_MAX_CONCURRENT = max(1, int(os.getenv("TEST_MAX_CONCURRENT", "4")))
TEST_MAX_QUEUED = max(1, int(os.getenv("TEST_MAX_QUEUED", "32")))
TEST_QUEUE_TIMEOUT = max(30, int(os.getenv("TEST_QUEUE_TIMEOUT", "180")))
PYTHON_RUNNER_IMAGE = os.getenv("PYTHON_RUNNER_IMAGE", "tracelab-python-runner:3.12-v1")
GCC_RUNNER_IMAGE = os.getenv("GCC_RUNNER_IMAGE", "tracelab-gcc-runner:14-v1")
TERMINAL_TIMEOUT_SECONDS = 10
TERMINAL_MAX_OUTPUT_BYTES = 16_000
TERMINAL_SLOTS = threading.BoundedSemaphore(2)
TERMINAL_ACTIVE = set()
TERMINAL_LOCK = threading.Lock()


class DockerTestQueue:
    """Process-local FIFO gate for Docker test runs.

    The MVP runs one Uvicorn worker. A distributed deployment should replace
    this with a shared queue such as Redis/RQ or Celery.
    """

    def __init__(self, max_concurrent, max_queued, wait_timeout):
        self.max_concurrent = max_concurrent
        self.max_queued = max_queued
        self.wait_timeout = wait_timeout
        self._condition = threading.Condition()
        self._waiting = []
        self._active = set()

    def acquire(self, sid):
        started = time.monotonic()
        with self._condition:
            if sid in self._active or sid in self._waiting:
                raise HTTPException(409, "该候选人的测试已经在排队或执行中")
            if len(self._waiting) >= self.max_queued:
                raise HTTPException(429, "测试等待队列已满，请稍后重试")
            self._waiting.append(sid)
            while True:
                is_next = self._waiting and self._waiting[0] == sid
                if is_next and len(self._active) < self.max_concurrent:
                    self._waiting.pop(0)
                    self._active.add(sid)
                    return time.monotonic() - started
                remaining = self.wait_timeout - (time.monotonic() - started)
                if remaining <= 0:
                    if sid in self._waiting:
                        self._waiting.remove(sid)
                    self._condition.notify_all()
                    raise HTTPException(504, "测试排队超时，请稍后重试")
                self._condition.wait(timeout=remaining)

    def release(self, sid):
        with self._condition:
            self._active.discard(sid)
            self._condition.notify_all()

    def status(self, sid):
        with self._condition:
            if sid in self._active:
                state, position = "running", 0
            elif sid in self._waiting:
                state, position = "queued", self._waiting.index(sid) + 1
            else:
                state, position = "idle", None
            return {
                "state": state,
                "position": position,
                "active": len(self._active),
                "queued": len(self._waiting),
                "max_concurrent": self.max_concurrent,
                "max_queued": self.max_queued,
            }


class RedisTestQueue:
    """Cross-process FIFO semaphore. Redis loss is detected before startup; local mode remains available."""

    def __init__(self, url, max_concurrent, max_queued, wait_timeout):
        import redis
        self.client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2)
        self.client.ping()
        self.max_concurrent = max_concurrent
        self.max_queued = max_queued
        self.wait_timeout = wait_timeout
        self.prefix = os.getenv("REDIS_QUEUE_PREFIX", "tracelab:tests")
        self.waiting = f"{self.prefix}:waiting"
        self.active = f"{self.prefix}:active"

    def acquire(self, sid):
        started = time.monotonic()
        score = time.time_ns()
        enqueue = """
        if redis.call('ZSCORE', KEYS[1], ARGV[1]) or redis.call('ZSCORE', KEYS[2], ARGV[1]) then return -1 end
        if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then return -2 end
        redis.call('ZADD', KEYS[1], ARGV[2], ARGV[1]); return 1
        """
        result = self.client.eval(enqueue, 2, self.waiting, self.active, sid, score, self.max_queued)
        if result == -1:
            raise HTTPException(409, "该候选人的测试已经在排队或执行中")
        if result == -2:
            raise HTTPException(429, "测试等待队列已满，请稍后重试")
        promote = """
        redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', tonumber(ARGV[2]))
        local rank=redis.call('ZRANK', KEYS[1], ARGV[1])
        if rank and rank < tonumber(ARGV[3]) and redis.call('ZCARD', KEYS[2]) < tonumber(ARGV[3]) then
          redis.call('ZREM', KEYS[1], ARGV[1]); redis.call('ZADD', KEYS[2], ARGV[4], ARGV[1]); return 1
        end
        return 0
        """
        while time.monotonic() - started < self.wait_timeout:
            expiry = time.time() - 60
            if self.client.eval(promote, 2, self.waiting, self.active, sid, expiry,
                                self.max_concurrent, time.time()):
                return time.monotonic() - started
            time.sleep(0.15)
        self.client.zrem(self.waiting, sid)
        raise HTTPException(504, "测试排队超时，请稍后重试")

    def release(self, sid):
        self.client.zrem(self.active, sid)

    def status(self, sid):
        if self.client.zscore(self.active, sid) is not None:
            state, position = "running", 0
        else:
            rank = self.client.zrank(self.waiting, sid)
            state, position = ("queued", rank + 1) if rank is not None else ("idle", None)
        return {"state": state, "position": position, "active": self.client.zcard(self.active),
                "queued": self.client.zcard(self.waiting), "max_concurrent": self.max_concurrent,
                "max_queued": self.max_queued}


try:
    TEST_QUEUE = RedisTestQueue(REDIS_URL, TEST_MAX_CONCURRENT, TEST_MAX_QUEUED, TEST_QUEUE_TIMEOUT) if REDIS_URL else DockerTestQueue(TEST_MAX_CONCURRENT, TEST_MAX_QUEUED, TEST_QUEUE_TIMEOUT)
    TEST_QUEUE_BACKEND = "redis" if REDIS_URL else "memory"
except Exception:
    TEST_QUEUE = DockerTestQueue(TEST_MAX_CONCURRENT, TEST_MAX_QUEUED, TEST_QUEUE_TIMEOUT)
    TEST_QUEUE_BACKEND = "memory-fallback"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


LEGACY_COURSE = json.loads((ROOT / "courseware/legacy.json").read_text(encoding="utf8"))


def seed_task_bank(conn):
    for task in TASKS:
        task_id = task["id"]
        # Only repair the two exact, unedited v1 fixtures containing diff markers.
        if task_id in {"backend-c-sum", "backend-cpp-unique"}:
            path = next(k for k in task["starter"] if k.startswith("tests/"))
            broken = dict(task, starter=dict(task["starter"]))
            broken["starter"][path] = task["starter"][path].replace("\n", "\n+").removesuffix("+")
            broken["hidden_tests"] = task["hidden_tests"].replace("\n", "\n+").removesuffix("+")
            conn.execute("""UPDATE question_task_versions SET definition=?
                WHERE task_id=? AND version=1 AND created_by_user_id IS NULL AND definition=?""",
                (json.dumps(task, ensure_ascii=False), task_id, json.dumps(broken, ensure_ascii=False)))
        timestamp = now()
        definition = json.dumps(task, ensure_ascii=False)
        existing = conn.execute(
            "SELECT current_version,active FROM question_tasks WHERE task_id=?", (task_id,)
        ).fetchone()
        # Archived product assessments retain their original review rubric.
        if existing and task_id.startswith("ai-pm-") and not existing["active"]:
            continue
        if existing and task_id not in LEGACY_COURSE:
            current = conn.execute("""SELECT definition,created_by_user_id
                FROM question_task_versions WHERE task_id=? AND version=?""",
                (task_id, existing["current_version"])).fetchone()
            # Examiner edits remain authoritative. Built-in changes create a new
            # version so existing exams keep their original task definition.
            if current and current["created_by_user_id"] is None and json.loads(current["definition"]) != task:
                version = existing["current_version"] + 1
                conn.execute("""INSERT INTO question_task_versions
                    (task_id,version,definition,created_at,created_by_user_id) VALUES(?,?,?,?,NULL)
                    ON CONFLICT(task_id,version) DO NOTHING""",
                    (task_id, version, definition, timestamp))
                conn.execute("""UPDATE question_tasks SET current_version=?,updated_at=?
                    WHERE task_id=? AND current_version=? AND EXISTS (
                        SELECT 1 FROM question_task_versions WHERE task_id=? AND version=?
                        AND definition=? AND created_by_user_id IS NULL)""",
                    (version, timestamp, task_id, existing["current_version"], task_id, version, definition))
            continue
        conn.execute("""INSERT INTO question_tasks
            (task_id,current_version,active,created_at,updated_at) VALUES(?,1,1,?,?)
            ON CONFLICT(task_id) DO NOTHING""", (task_id, timestamp, timestamp))
        conn.execute("""INSERT INTO question_task_versions
            (task_id,version,definition,created_at,created_by_user_id) VALUES(?,1,?,?,NULL)
            ON CONFLICT(task_id,version) DO NOTHING""",
            (task_id, json.dumps(task, ensure_ascii=False), timestamp))
        if task_id in LEGACY_COURSE and task.get("repository"):
            previous = conn.execute("""SELECT v.definition FROM question_task_versions v
                JOIN question_tasks t ON t.task_id=v.task_id AND t.current_version=v.version
                WHERE v.task_id=? AND v.version=1 AND v.created_by_user_id IS NULL""", (task_id,))
            row = previous.fetchone() if previous is not None else None
            if row:
                canonical = json.dumps(json.loads(row["definition"]), ensure_ascii=False, sort_keys=True)
                if hashlib.sha256(canonical.encode()).hexdigest() == LEGACY_COURSE[task_id]:
                    definition = json.dumps(task, ensure_ascii=False)
                    conn.execute("""INSERT INTO question_task_versions
                        (task_id,version,definition,created_at,created_by_user_id) VALUES(?,2,?,?,NULL)
                        ON CONFLICT(task_id,version) DO NOTHING""", (task_id,definition,timestamp))
                    conn.execute("""UPDATE question_tasks SET current_version=2,updated_at=?
                        WHERE task_id=? AND current_version=1 AND EXISTS
                        (SELECT 1 FROM question_task_versions WHERE task_id=? AND version=2 AND definition=?)""",
                        (timestamp,task_id,task_id,definition))


class PostgresConnection:
    def __init__(self):
        import psycopg
        from psycopg.rows import dict_row
        self.connection = psycopg.connect(DATABASE_URL, row_factory=dict_row)

    def execute(self, sql, params=()):
        return self.connection.execute(sql.replace("?", "%s"), params)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.connection.rollback() if exc_type else self.connection.commit()
        self.connection.close()

    def close(self):
        self.connection.close()


class SQLiteConnection(sqlite3.Connection):
    """Commit or roll back the transaction, then release the connection."""

    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def db():
    if USING_POSTGRES:
        return PostgresConnection()
    conn = sqlite3.connect(DB_PATH, timeout=20, factory=SQLiteConnection)
    conn.row_factory = sqlite3.Row
    return conn


def setup_postgres():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, username TEXT NOT NULL, display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL, password_salt TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('candidate','examiner','admin')), created_at TEXT NOT NULL,
            locale TEXT NOT NULL DEFAULT 'zh-CN', status TEXT NOT NULL DEFAULT 'active', permissions TEXT)""")
        migrate_postgres_users(conn)
        create_audit_table(conn)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower ON users(LOWER(username))")
        conn.execute("""CREATE TABLE IF NOT EXISTS auth_sessions (
            token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL, expires_at TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY, task_id TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL,
            files TEXT NOT NULL, notes TEXT NOT NULL, last_result TEXT, submission TEXT,
            candidate_name TEXT NOT NULL DEFAULT '未命名候选人', exam_code TEXT,
            duration_minutes INTEGER NOT NULL DEFAULT 60, ai_limit INTEGER NOT NULL DEFAULT 10,
            joined_at TEXT, user_id TEXT, created_by_user_id TEXT, exam_template_id TEXT,
            deadline_at TEXT, valid_from TEXT, valid_until TEXT, max_attempts INTEGER NOT NULL DEFAULT 1,
            assigned_user_ids TEXT NOT NULL DEFAULT '[]', revoked_at TEXT, paused_at TEXT,
            pause_remaining_seconds INTEGER, revision INTEGER NOT NULL DEFAULT 0,
            auto_submitted INTEGER NOT NULL DEFAULT 0, workspace_dirs TEXT NOT NULL DEFAULT '[]',
            task_version INTEGER NOT NULL DEFAULT 1, manual_grade TEXT)""")
        conn.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS manual_grade TEXT")
        conn.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS workspace_dirs TEXT NOT NULL DEFAULT '[]'")
        conn.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS is_mock INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS task_version INTEGER NOT NULL DEFAULT 1")
        conn.execute("""CREATE TABLE IF NOT EXISTS events (
            id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, session_id TEXT NOT NULL,
            at TEXT NOT NULL, type TEXT NOT NULL, detail TEXT NOT NULL, prev_hash TEXT, event_hash TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS test_jobs (
            session_id TEXT PRIMARY KEY, state TEXT NOT NULL, position INTEGER,
            created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT, error TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS training_jobs (
            id TEXT PRIMARY KEY, session_id TEXT NOT NULL, backend TEXT NOT NULL,
            state TEXT NOT NULL, created_at TEXT NOT NULL, started_at TEXT,
            finished_at TEXT, heartbeat_at TEXT, worker_id TEXT,
            cancel_requested INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL,
            snapshot TEXT NOT NULL, config TEXT NOT NULL, logs TEXT NOT NULL DEFAULT '',
            metrics TEXT, evaluation TEXT, target_passed INTEGER,
            artifacts TEXT NOT NULL DEFAULT '[]', error TEXT)""")
        conn.execute("ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS evaluation TEXT")
        conn.execute("ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS target_passed INTEGER")
        conn.execute("""CREATE TABLE IF NOT EXISTS training_workers (
            id TEXT PRIMARY KEY, backend TEXT NOT NULL, last_seen TEXT NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_training_jobs_session ON training_jobs(session_id,created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_training_jobs_queue ON training_jobs(backend,state,created_at)")
        conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_training_one_active
            ON training_jobs(session_id) WHERE state IN ('queued','running')""")
        conn.execute("""CREATE TABLE IF NOT EXISTS question_tasks (
            task_id TEXT PRIMARY KEY, current_version INTEGER NOT NULL,
            active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS question_task_versions (
            task_id TEXT NOT NULL REFERENCES question_tasks(task_id), version INTEGER NOT NULL,
            definition TEXT NOT NULL, created_at TEXT NOT NULL, created_by_user_id TEXT,
            PRIMARY KEY(task_id,version))""")
        for sql in ("CREATE INDEX IF NOT EXISTS idx_sessions_exam_code ON sessions(exam_code)",
                    "CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id)",
                    "CREATE INDEX IF NOT EXISTS idx_sessions_creator ON sessions(created_by_user_id)",
                    "CREATE INDEX IF NOT EXISTS idx_auth_user ON auth_sessions(user_id)"):
            conn.execute(sql)
        conn.execute("UPDATE test_jobs SET state='interrupted',finished_at=? WHERE state IN ('queued','running')", (now(),))
        seed_task_bank(conn)


def setup_db():
    if USING_POSTGRES:
        setup_postgres()
        return
    with db() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY, task_id TEXT NOT NULL, created_at TEXT NOT NULL,
            status TEXT NOT NULL, files TEXT NOT NULL, notes TEXT NOT NULL,
            last_result TEXT, submission TEXT, task_version INTEGER NOT NULL DEFAULT 1)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL,
            at TEXT NOT NULL, type TEXT NOT NULL, detail TEXT NOT NULL)""")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
        if "candidate_name" not in columns:
            conn.execute("ALTER TABLE sessions ADD COLUMN candidate_name TEXT NOT NULL DEFAULT '未命名候选人'")
        migrations = {
            "exam_code": "TEXT",
            "duration_minutes": "INTEGER NOT NULL DEFAULT 60",
            "ai_limit": "INTEGER NOT NULL DEFAULT 10",
            "joined_at": "TEXT",
        }
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
        for name, definition in migrations.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE sessions ADD COLUMN {name} {definition}")
        # One exam code is intentionally reusable: each join creates an isolated
        # candidate session. Migrate the original single-use unique index.
        indexes = conn.execute("PRAGMA index_list(sessions)").fetchall()
        for index in indexes:
            if index[1] == "idx_sessions_exam_code" and index[2]:
                conn.execute("DROP INDEX idx_sessions_exam_code")
                break
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_exam_code ON sessions(exam_code)")
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            display_name TEXT NOT NULL, password_hash TEXT NOT NULL,
            password_salt TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('candidate','examiner','admin')),
            created_at TEXT NOT NULL, locale TEXT NOT NULL DEFAULT 'zh-CN',
            status TEXT NOT NULL DEFAULT 'active', permissions TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS auth_sessions (
            token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL,
            created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id))""")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
        for name in ("user_id", "created_by_user_id"):
            if name not in columns:
                conn.execute(f"ALTER TABLE sessions ADD COLUMN {name} TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_creator ON sessions(created_by_user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_auth_user ON auth_sessions(user_id)")
        event_columns = {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
        for name in ("prev_hash", "event_hash"):
            if name not in event_columns:
                conn.execute(f"ALTER TABLE events ADD COLUMN {name} TEXT")
        user_columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
        if "locale" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN locale TEXT NOT NULL DEFAULT 'zh-CN'")
        migrate_sqlite_users(conn)
        create_audit_table(conn)
        session_columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
        p0_migrations = {
            "exam_template_id": "TEXT", "deadline_at": "TEXT", "valid_from": "TEXT",
            "valid_until": "TEXT", "max_attempts": "INTEGER NOT NULL DEFAULT 1",
            "assigned_user_ids": "TEXT NOT NULL DEFAULT '[]'", "revoked_at": "TEXT",
            "paused_at": "TEXT", "pause_remaining_seconds": "INTEGER",
            "revision": "INTEGER NOT NULL DEFAULT 0", "auto_submitted": "INTEGER NOT NULL DEFAULT 0",
            "manual_grade": "TEXT",
            "workspace_dirs": "TEXT NOT NULL DEFAULT '[]'",
            "is_mock": "INTEGER NOT NULL DEFAULT 0",
            "task_version": "INTEGER NOT NULL DEFAULT 1",
        }
        for name, definition in p0_migrations.items():
            if name not in session_columns:
                conn.execute(f"ALTER TABLE sessions ADD COLUMN {name} {definition}")
        conn.execute("""CREATE TABLE IF NOT EXISTS test_jobs (
            session_id TEXT PRIMARY KEY, state TEXT NOT NULL, position INTEGER,
            created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT, error TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS training_jobs (
            id TEXT PRIMARY KEY, session_id TEXT NOT NULL, backend TEXT NOT NULL,
            state TEXT NOT NULL, created_at TEXT NOT NULL, started_at TEXT,
            finished_at TEXT, heartbeat_at TEXT, worker_id TEXT,
            cancel_requested INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL,
            snapshot TEXT NOT NULL, config TEXT NOT NULL, logs TEXT NOT NULL DEFAULT '',
            metrics TEXT, evaluation TEXT, target_passed INTEGER,
            artifacts TEXT NOT NULL DEFAULT '[]', error TEXT)""")
        training_columns = {row["name"] for row in conn.execute("PRAGMA table_info(training_jobs)")}
        for name, kind in (("evaluation", "TEXT"), ("target_passed", "INTEGER")):
            if name not in training_columns:
                conn.execute(f"ALTER TABLE training_jobs ADD COLUMN {name} {kind}")
        conn.execute("""CREATE TABLE IF NOT EXISTS training_workers (
            id TEXT PRIMARY KEY, backend TEXT NOT NULL, last_seen TEXT NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_training_jobs_session ON training_jobs(session_id,created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_training_jobs_queue ON training_jobs(backend,state,created_at)")
        conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_training_one_active
            ON training_jobs(session_id) WHERE state IN ('queued','running')""")
        conn.execute("""CREATE TABLE IF NOT EXISTS question_tasks (
            task_id TEXT PRIMARY KEY, current_version INTEGER NOT NULL,
            active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS question_task_versions (
            task_id TEXT NOT NULL REFERENCES question_tasks(task_id), version INTEGER NOT NULL,
            definition TEXT NOT NULL, created_at TEXT NOT NULL, created_by_user_id TEXT,
            PRIMARY KEY(task_id,version))""")
        conn.execute("UPDATE test_jobs SET state='interrupted',finished_at=? WHERE state IN ('queued','running')",
                     (datetime.now(timezone.utc).isoformat(timespec="seconds"),))
        seed_task_bank(conn)


setup_db()
model_profiles = model_manager.Profiles(db, APP_SECRET, USING_POSTGRES)


TASK_TYPES = {"bug-fix", "feature", "algorithm"}
TASK_FIELDS = {
    "id", "order", "role", "title", "level", "type", "tags", "duration_minutes",
    "description", "checklist", "starter", "editable", "hidden_tests", "entry",
    "runtime", "image", "hidden_test_path", "test_command", "hidden_test_command",
    "test_count_per_suite", "hidden_test_count", "repository", "assets",
    "training", "training_evaluator", "training_target",
}


def task_for(task_id, version=None, require_active=False):
    with db() as conn:
        if version is None:
            row = conn.execute("""SELECT v.definition,v.version,t.active FROM question_tasks t
                JOIN question_task_versions v ON v.task_id=t.task_id AND v.version=t.current_version
                WHERE t.task_id=?""", (task_id,)).fetchone()
        else:
            row = conn.execute("""SELECT v.definition,v.version,t.active FROM question_task_versions v
                JOIN question_tasks t ON t.task_id=v.task_id
                WHERE v.task_id=? AND v.version=?""", (task_id, version)).fetchone()
    if not row or (require_active and not row["active"]):
        raise HTTPException(404, "题库中不存在该题目版本")
    task = json.loads(row["definition"])
    task["version"] = row["version"]
    return task


def is_mock_task(task):
    return task["level"] == "初级"


@lru_cache(maxsize=128)
def _catalog_summary(definition):
    # Cache only the public listing. An edited definition gets a new cache key.
    return catalog_view(json.loads(definition))


def task_catalog(include_archived=False, *, mock=False, summary=False):
    query = """SELECT v.definition,v.version,t.active FROM question_tasks t
        JOIN question_task_versions v ON v.task_id=t.task_id AND v.version=t.current_version"""
    if not include_archived:
        query += " WHERE t.active=1"
    with db() as conn:
        rows = conn.execute(query).fetchall()
    tasks = []
    for row in rows:
        task = (_catalog_summary(row["definition"]).copy() if summary
                else json.loads(row["definition"]))
        task["version"] = row["version"]
        task["active"] = bool(row["active"])
        if mock is None or is_mock_task(task) == mock:
            tasks.append(task)
    return sorted(tasks, key=lambda task: (task.get("order", 999), task["title"].casefold()))


def validate_task_definition(data, expected_id=None):
    if not isinstance(data, dict):
        raise HTTPException(422, "题目定义必须是 JSON 对象")
    task = {key: value for key, value in data.items() if key in TASK_FIELDS}
    task_id = task.get("id")
    if not isinstance(task_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,79}", task_id):
        raise HTTPException(422, "题目 id 只能包含小写字母、数字和连字符")
    if expected_id and task_id != expected_id:
        raise HTTPException(422, "题目 id 创建后不可修改")
    for key, limit in (("title", 120), ("role", 80), ("level", 40), ("description", 10000)):
        value = task.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise HTTPException(422, f"{key} 必须是 1 到 {limit} 个字符")
    if not isinstance(task.get("type"), str) or task["type"] not in TASK_TYPES:
        raise HTTPException(422, "题型必须是 bug-fix、feature 或 algorithm")
    duration = task.get("duration_minutes", 60)
    if not isinstance(duration, int) or isinstance(duration, bool) or not 5 <= duration <= 480:
        raise HTTPException(422, "duration_minutes 必须在 5 到 480 之间")
    task["duration_minutes"] = duration
    task["order"] = task.get("order", 999)
    if not isinstance(task["order"], int) or isinstance(task["order"], bool):
        raise HTTPException(422, "order 必须是整数")
    for key in ("tags", "checklist"):
        values = task.get(key, [])
        if not isinstance(values, list) or any(not isinstance(value, str) or len(value) > 300 for value in values):
            raise HTTPException(422, f"{key} 必须是字符串数组")
        task[key] = values
    starter = task.get("starter")
    if not isinstance(starter, dict) or not starter:
        raise HTTPException(422, "starter 必须包含初始文件")

    def valid_path(path):
        if (not isinstance(path, str) or not path or len(path) > 240 or "\\" in path
                or re.search(r"[\x00-\x1f]", path)):
            return False
        parsed = PurePosixPath(path)
        return (not parsed.is_absolute() and path == parsed.as_posix()
                and all(part not in ("", ".", "..") and not part.startswith(".") for part in parsed.parts))

    if any(not valid_path(path) or not isinstance(content, str) for path, content in starter.items()):
        raise HTTPException(422, "starter 的文件路径或内容无效")
    project = expert_runtime.profile(task)
    if project or task_id in expert_runtime.PROJECTS or task["level"] == "专家级":
        original = next((t for t in TASKS if t["id"] == task_id), None)
        if (not project or not original or not task.get("repository") or task.get("runtime") != "python"
                or task.get("hidden_tests") != original["hidden_tests"]
                or task.get("editable") != original["editable"]
                or any(starter.get(k) != original["starter"][k] for k in ("tests/run.py", "tests/runner.json"))):
            raise HTTPException(422, "专家题必须使用已安装的项目、运行器与验收资源")
    size_limit = 16 if project else 3
    if sum(len(content.encode()) for content in starter.values()) > size_limit * 1_000_000:
        raise HTTPException(422, f"题目初始文件总长度不能超过 {size_limit} MB")
    if task.get("assets"):
        original = next((t for t in TASKS if t["id"] == task_id), {})
        if original.get("assets") != task["assets"] or not set(task["assets"]) <= starter.keys():
            raise HTTPException(422, "资源清单必须来自同一工程题")
    if task.get("repository") and not isinstance(task["repository"],bool):
        raise HTTPException(422, "工程标记无效")
    editable = task.get("editable")
    if (not isinstance(editable, list) or not editable
            or any(not isinstance(path, str) or path not in starter for path in editable)
            or len(set(editable)) != len(editable)):
        raise HTTPException(422, "editable 必须是 starter 中不重复的文件路径")
    if task.get("repository") and any(not f.startswith("repo/") or f in task.get("assets",{}) for f in editable):
        raise HTTPException(422, "工程题只能编辑 repo 下的非资源文件")
    entry = task.get("entry")
    if (not isinstance(entry, dict) or entry.get("file") not in editable
            or not isinstance(entry.get("function"), str)
            or not re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", entry["function"])):
        raise HTTPException(422, "entry 必须指向可编辑文件并包含有效函数名")
    hidden_tests = task.get("hidden_tests")
    if not isinstance(hidden_tests, str) or not hidden_tests or len(hidden_tests) > 100_000:
        raise HTTPException(422, "hidden_tests 必须是 1 到 100000 个字符")
    if "hidden_test_count" in task:
        count = task["hidden_test_count"]
        if type(count) is not int or not 1 <= count <= 1000:
            raise HTTPException(422, "隐藏测试数量必须为 1 到 1000 的整数")
    runtime = task.get("runtime", "python")
    if not isinstance(runtime, str) or runtime not in {"python", "node", "c", "cpp"}:
        raise HTTPException(422, "runtime 仅支持 python、node、c 或 cpp")
    task["runtime"] = runtime
    default_images = {"python": PYTHON_RUNNER_IMAGE, "node": "node:22-slim",
                      "c": GCC_RUNNER_IMAGE, "cpp": GCC_RUNNER_IMAGE}
    default_image = expert_runtime.image(task) if project else default_images[runtime]
    if task.get("image", default_image) != default_image:
        raise HTTPException(422, "题目只能使用服务端配置的隔离评测镜像")
    task["image"] = default_image
    training = task.get("training")
    if training is not None:
        if runtime != "python" or not isinstance(training, dict):
            raise HTTPException(422, "训练仅支持 Python 题目")
        module = training.get("module")
        backends = training.get("backends")
        seconds = training.get("max_seconds")
        runs = training.get("max_runs")
        if not isinstance(module, str) or not re.fullmatch(r"app(?:\.[A-Za-z_][A-Za-z0-9_]*)+", module):
            raise HTTPException(422, "训练入口必须是 app 下的 Python 模块")
        if not isinstance(backends, list) or not backends or len(set(backends)) != len(backends) or any(
                backend not in {"cpu", "gpu"} for backend in backends):
            raise HTTPException(422, "训练后端只能是 cpu 或 gpu")
        if not isinstance(seconds, int) or isinstance(seconds, bool) or not 30 <= seconds <= 3600:
            raise HTTPException(422, "训练时限必须在 30 到 3600 秒之间")
        if not isinstance(runs, int) or isinstance(runs, bool) or not 1 <= runs <= 20:
            raise HTTPException(422, "训练次数必须在 1 到 20 次之间")
        task["training"] = {"module": module, "backends": backends,
                            "max_seconds": seconds, "max_runs": runs}
        evaluator = task.get("training_evaluator")
        target = task.get("training_target")
        if evaluator is not None and (not isinstance(evaluator, str) or not evaluator.strip()
                                      or len(evaluator) > 50_000):
            raise HTTPException(422, "训练隐藏评估脚本无效")
        if target is not None:
            if (not isinstance(target, dict) or not isinstance(target.get("metric"), str)
                    or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", target["metric"])
                    or target.get("direction") not in {"min", "max"}
                    or not isinstance(target.get("threshold"), (int, float))
                    or isinstance(target["threshold"], bool)
                    or not math.isfinite(target["threshold"]) or evaluator is None):
                raise HTTPException(422, "训练评估目标无效")
            task["training_target"] = {"metric": target["metric"],
                                       "direction": target["direction"],
                                       "threshold": target["threshold"]}
    elif task.get("training_evaluator") is not None or task.get("training_target") is not None:
        raise HTTPException(422, "训练评估需要先配置训练入口")
    if runtime in ("c", "cpp"):
        for field in ("test_command", "hidden_test_command"):
            command = task.get(field)
            if (not isinstance(command, list) or len(command) != 3 or command[:2] != ["sh", "-c"]
                    or not isinstance(command[2], str) or not command[2] or len(command[2]) > 2000):
                raise HTTPException(422, f"{field} 必须是受支持的原生编译测试命令")
        count = task.get("test_count_per_suite")
        if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 1000:
            raise HTTPException(422, "test_count_per_suite 必须是 1 到 1000 的整数")
    else:
        default_command = (["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]
                           if runtime == "python" else ["node", "--test"])
        if project:
            default_command = expert_runtime.COMMAND.copy()
        if runtime == "node" and task.get("repository"):
            default_command = ["node","--test","tests/public.test.js"]
        if task.get("test_command", default_command) != default_command:
            raise HTTPException(422, "题目必须使用受支持的隔离测试命令")
        task["test_command"] = default_command
    hidden_defaults = {"python": "tests/test_hidden.py", "node": "tests/hidden.test.js",
                       "c": "tests/hidden.c", "cpp": "tests/hidden.cpp"}
    hidden_path = task.get("hidden_test_path", hidden_defaults[runtime])
    if not valid_path(hidden_path) or hidden_path in starter:
        raise HTTPException(422, "hidden_test_path 无效或与初始文件冲突")
    task["hidden_test_path"] = hidden_path
    encoded_size = len(json.dumps(task, ensure_ascii=False).encode("utf8"))
    if encoded_size > (18_000_000 if project else 4_000_000):
        raise HTTPException(422, f"题目定义不能超过 {18 if project else 4} MB")
    return task


def save_new_task(data, creator_id, expected_id=None):
    submitted_version = data.get("version") if isinstance(data, dict) else None
    task = validate_task_definition(data, expected_id)
    timestamp = now()
    with db() as conn:
        current = conn.execute("SELECT current_version FROM question_tasks WHERE task_id=?", (task["id"],)).fetchone()
        if expected_id is None and current:
            raise HTTPException(409, "题目 id 已存在")
        if expected_id is not None and not current:
            raise HTTPException(404, "题目不存在")
        if current and submitted_version != current["current_version"]:
            raise HTTPException(409, "题目已有新版本，请重新加载后再修改")
        version = current["current_version"] + 1 if current else 1
        if current:
            conn.execute("UPDATE question_tasks SET current_version=?,active=1,updated_at=? WHERE task_id=?",
                         (version, timestamp, task["id"]))
        else:
            conn.execute("""INSERT INTO question_tasks
                (task_id,current_version,active,created_at,updated_at) VALUES(?,?,1,?,?)""",
                (task["id"], version, timestamp, timestamp))
        conn.execute("""INSERT INTO question_task_versions
            (task_id,version,definition,created_at,created_by_user_id) VALUES(?,?,?,?,?)""",
            (task["id"], version, json.dumps(task, ensure_ascii=False), timestamp, creator_id))
    task["version"] = version
    return task


AUTH_COOKIE = "tracelab_auth"
CSRF_COOKIE = "tracelab_csrf"
AUTH_MAX_AGE = 7 * 24 * 60 * 60
AUTH_SECURE_COOKIE = os.getenv("AUTH_SECURE_COOKIE", "0") == "1"
LOGIN_WINDOW_SECONDS = 300
LOGIN_MAX_FAILURES = 5
LOGIN_FAILURES = {}
LOGIN_FAILURES_LOCK = threading.Lock()
GIT_LOCK = threading.Lock()
HARNESS_RUNS = {}
HARNESS_RUNS_LOCK = threading.Lock()


def public_user(row):
    return {"id": row["id"], "username": row["username"],
            "display_name": row["display_name"], "role": row["role"],
            "locale": row["locale"] if "locale" in row.keys() else "zh-CN",
            "status": row["status"], "permissions": permissions_for(row)}


def password_digest(password, salt_hex=None):
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 240_000)
    return salt.hex(), digest.hex()


def validate_password(password):
    if not 8 <= len(password) <= 128 or not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
        raise HTTPException(422, "密码须为 8–128 位，包含英文字母和数字")


def lock_accounts(conn):
    if USING_POSTGRES:
        conn.execute("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE")
    else:
        conn.execute("BEGIN IMMEDIATE")


def bootstrap_admin(username, display_name, password):
    """Create the first administrator through trusted local deployment tooling."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,32}", username) or not 1 <= len(display_name.strip()) <= 60:
        raise HTTPException(422, "管理员用户名或姓名格式无效")
    validate_password(password)
    salt, digest = password_digest(password)
    with db() as conn:
        lock_accounts(conn)
        if conn.execute("SELECT id FROM users WHERE role='admin' LIMIT 1").fetchone():
            raise HTTPException(409, "已存在管理员，请通过管理后台创建或分配权限")
        user_id = str(uuid.uuid4())
        result = conn.execute("""INSERT INTO users
            (id,username,display_name,password_hash,password_salt,role,created_at,locale,status)
            VALUES(?,?,?,?,?,'admin',?,'zh-CN','active') ON CONFLICT DO NOTHING""",
            (user_id, username, display_name.strip(), digest, salt, now()))
        if result.rowcount != 1:
            raise HTTPException(409, "用户名已存在")
    return user_id


def current_user(request, required=True):
    token = request.cookies.get(AUTH_COOKIE, "")
    if token:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with db() as conn:
            row = conn.execute("""SELECT u.* FROM auth_sessions a JOIN users u ON u.id=a.user_id
                WHERE a.token_hash=? AND a.expires_at>? AND u.status='active'""", (token_hash, now())).fetchone()
        if row:
            return row
    if required:
        raise HTTPException(401, "请先登录")
    return None


def require_role(request, role):
    user = current_user(request)
    if user["role"] != role:
        name = {"examiner": "考官", "candidate": "考生", "admin": "管理员"}[role]
        raise HTTPException(403, f"该功能仅限{name}账号")
    return user


def require_permission(request, *permissions):
    user = current_user(request)
    if not can(user, *permissions):
        raise HTTPException(403, "当前账号没有该功能的权限")
    return user


def exam_grant(request, sid):
    login = request.cookies.get(AUTH_COOKIE, "")
    return hmac.new(APP_SECRET, f"exam:{sid}:{login}".encode(), hashlib.sha256).hexdigest()


def authorize_session(request, sid, examiner_read=False, *, allow_result=False):
    user = current_user(request)
    row = row_or_404(sid)
    if examiner_read and not row["is_mock"] and can(user, "manage_exams", "grade_exams"):
        return row, user
    if user["role"] != "candidate" or row["user_id"] != user["id"]:
        raise HTTPException(403, "你无权访问该考试记录")
    if not row["is_mock"]:
        if row["status"] == "active" and remaining_seconds(row) <= 0:
            row = enforce_deadline(sid)
        if row["status"] == "submitted":
            if not allow_result:
                raise HTTPException(409, "已交卷，仅可查看分数")
        elif row["exam_template_id"] and not hmac.compare_digest(
            request.cookies.get(f"exam_{sid}", "").encode(), exam_grant(request, sid).encode()
        ):
            raise HTTPException(403, "请重新输入考试码")
    return row, user


def create_login(conn, user_id, response):
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    conn.execute("DELETE FROM auth_sessions WHERE expires_at<=?", (now(),))
    conn.execute("INSERT INTO auth_sessions VALUES(?,?,?,?)",
                 (hashlib.sha256(token.encode()).hexdigest(), user_id, now(),
                  (datetime.now(timezone.utc) + timedelta(seconds=AUTH_MAX_AGE)).isoformat(timespec="seconds")))
    response.set_cookie(AUTH_COOKIE, token, max_age=AUTH_MAX_AGE, httponly=True,
                        samesite="strict", secure=AUTH_SECURE_COOKIE, path="/")
    response.set_cookie(CSRF_COOKIE, csrf_token, max_age=AUTH_MAX_AGE, httponly=False,
                        samesite="strict", secure=AUTH_SECURE_COOKIE, path="/")


@app.middleware("http")
async def csrf_protection(request: Request, call_next):
    if (request.url.path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and request.url.path not in {"/api/auth/login", "/api/auth/register"}
            and request.cookies.get(AUTH_COOKIE)):
        cookie_token = request.cookies.get(CSRF_COOKIE, "")
        header_token = request.headers.get("X-CSRF-Token", "")
        if not cookie_token or not hmac.compare_digest(cookie_token, header_token):
            return Response(content=json.dumps({"detail": "请求安全校验失败，请刷新页面后重试"}, ensure_ascii=False),
                            status_code=403, media_type="application/json")
    return await call_next(request)


def event(conn, sid, kind, detail):
    at = now()
    encoded = json.dumps(detail, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    previous = conn.execute("SELECT event_hash FROM events WHERE session_id=? ORDER BY id DESC LIMIT 1", (sid,)).fetchone()
    prev_hash = (previous["event_hash"] if previous and previous["event_hash"] else "")
    payload = f"{sid}\n{at}\n{kind}\n{encoded}\n{prev_hash}".encode()
    event_hash = hmac.new(APP_SECRET, payload, hashlib.sha256).hexdigest()
    conn.execute("INSERT INTO events (session_id,at,type,detail,prev_hash,event_hash) VALUES(?,?,?,?,?,?)",
                 (sid, at, kind, encoded, prev_hash, event_hash))


def verify_event_chain(sid):
    with db() as conn:
        rows = conn.execute("SELECT at,type,detail,prev_hash,event_hash FROM events WHERE session_id=? ORDER BY id", (sid,)).fetchall()
    previous = ""
    for row in rows:
        payload = f"{sid}\n{row['at']}\n{row['type']}\n{row['detail']}\n{previous}".encode()
        expected = hmac.new(APP_SECRET, payload, hashlib.sha256).hexdigest()
        if row["prev_hash"] != previous or not row["event_hash"] or not hmac.compare_digest(row["event_hash"], expected):
            return False
        previous = row["event_hash"]
    return True


def repo_path(sid):
    if not re.fullmatch(r"[0-9a-f-]{36}", sid):
        raise HTTPException(400, "无效会话编号")
    return REPO_ROOT / sid


def git_run(sid, *args, check=True):
    result = subprocess.run(["git", *args], cwd=repo_path(sid), capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=10, check=False,
                            env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"})
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or "Git operation failed")
    return result.stdout


def init_session_repo(sid, files):
    root = repo_path(sid).resolve()
    with GIT_LOCK:
        root.mkdir(parents=True, exist_ok=True)
        if not (root / ".git").exists():
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True, timeout=10)
            git_run(sid, "config", "user.name", "TraceLab")
            git_run(sid, "config", "user.email", "audit@tracelab.local")
        for path, content in files.items():
            target = root / path
            if root not in target.resolve().parents:
                raise RuntimeError("Unsafe repository path")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        git_run(sid, "add", "--all")
        if git_run(sid, "status", "--porcelain").strip():
            git_run(sid, "commit", "-q", "-m", "考试开始：保存初始代码")


def commit_session_file(sid, path, content, message=None):
    root = repo_path(sid).resolve()
    with GIT_LOCK:
        if not (root / ".git").exists():
            return
        target = root / path
        if root not in target.resolve().parents:
            raise RuntimeError("Unsafe repository path")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        git_run(sid, "add", "--", path)
        if git_run(sid, "status", "--porcelain", "--", path).strip():
            git_run(sid, "commit", "-q", "-m", message or f"自动保存：{path}")


def row_or_404(sid):
    with db() as conn:
        r = conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    if not r:
        raise HTTPException(404, "考试会话不存在")
    return r


def parse_time(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def remaining_seconds(r):
    if r["status"] == "paused":
        return max(0, int(r["pause_remaining_seconds"] or 0))
    deadline = parse_time(r["deadline_at"])
    if not deadline:
        deadline = parse_time(r["joined_at"] or r["created_at"]) + timedelta(minutes=r["duration_minutes"])
    return max(0, int((deadline - datetime.now(timezone.utc)).total_seconds()))


def effective_deadline(r):
    deadline = parse_time(r["deadline_at"])
    if not deadline:
        deadline = parse_time(r["joined_at"] or r["created_at"]) + timedelta(minutes=r["duration_minutes"])
    return deadline.isoformat(timespec="seconds")


def finalize_submission(sid, automatic=False, reason=None):
    r = row_or_404(sid)
    if r["status"] == "submitted":
        return
    events = timeline(sid)
    result = json.loads(r["last_result"]) if r["last_result"] else None
    task = task_for(r["task_id"], r["task_version"])
    benchmark = None
    if (task.get("training_target") or {}).get("metric") == "benchmark_score":
        with db() as conn:
            benchmark = conn.execute("""SELECT id,evaluation FROM training_jobs
                WHERE session_id=? AND revision=? AND state='completed'
                ORDER BY finished_at DESC,created_at DESC,id DESC LIMIT 1""",
                (sid, r["revision"])).fetchone()
    score = score_session(events, result, r["notes"], task, benchmark)
    submission = {"at": now(), "score": score, "automatic": automatic, "reason": reason}
    signed = json.dumps(submission, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    submission["integrity_signature"] = hmac.new(APP_SECRET, f"{sid}\n{signed}".encode(), hashlib.sha256).hexdigest()
    with db() as conn:
        conn.execute("UPDATE sessions SET status='submitted',submission=?,auto_submitted=? WHERE id=?",
                     (json.dumps(submission, ensure_ascii=False), int(automatic), sid))
        event(conn, sid, "exam_auto_submitted" if automatic else "exam_submitted",
              {"auto_subtotal": score["auto_subtotal"], "reason": reason})


def enforce_deadline(sid):
    r = row_or_404(sid)
    if r["status"] == "active" and remaining_seconds(r) <= 0:
        finalize_submission(sid, automatic=True, reason="time_expired")
        return row_or_404(sid)
    return r


def require_active(r):
    r = enforce_deadline(r["id"])
    if r["status"] == "paused":
        raise HTTPException(409, "考试已被考官暂停")
    if r["status"] != "active":
        raise HTTPException(409, "考试尚未开始或已经结束")
    return r


def timeline(sid):
    with db() as conn:
        rows = conn.execute("SELECT id,at,type,detail FROM events WHERE session_id=? ORDER BY id", (sid,)).fetchall()
    return [{"id": r["id"], "at": r["at"], "type": r["type"], "detail": json.loads(r["detail"])} for r in rows]


def session_view(sid, *, candidate=False):
    r = enforce_deadline(sid)
    if candidate and not r["is_mock"] and r["status"] == "submitted":
        return candidate_result(r)
    task = task_for(r["task_id"], r["task_version"])
    files = json.loads(r["files"])
    edits = []
    for name in sorted(files):
        before = task["starter"].get(name, "")
        if before != files[name]:
            edits.extend(difflib.unified_diff(before.splitlines(), files[name].splitlines(),
                         fromfile=f"original/{name}", tofile=f"current/{name}", lineterm=""))
    events = timeline(sid)
    ai_used = sum(1 for item in events if item["type"] == "agent_prompt")
    submission = json.loads(r["submission"]) if r["submission"] else None
    with db() as conn:
        training_row = conn.execute("""SELECT id,backend,state,metrics,evaluation,target_passed,artifacts
            FROM training_jobs WHERE session_id=? ORDER BY created_at DESC,id DESC LIMIT 1""", (sid,)).fetchone()
    training_summary = None if not training_row else {
        "id": training_row["id"], "backend": training_row["backend"], "state": training_row["state"],
        "metrics": json.loads(training_row["metrics"]) if training_row["metrics"] else None,
        "evaluation": json.loads(training_row["evaluation"]) if training_row["evaluation"] else None,
        "target_passed": None if training_row["target_passed"] is None else bool(training_row["target_passed"]),
        "artifacts": json.loads(training_row["artifacts"]),
    }
    submission_integrity = True
    if submission:
        signature = submission.pop("integrity_signature", None)
        signed = json.dumps(submission, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        expected = hmac.new(APP_SECRET, f"{sid}\n{signed}".encode(), hashlib.sha256).hexdigest()
        submission_integrity = bool(signature and hmac.compare_digest(signature, expected))
        submission["integrity_signature"] = signature
    manual_grade = json.loads(r["manual_grade"]) if r["manual_grade"] else None
    manual_grade_integrity = True
    if manual_grade:
        sig = manual_grade.pop("integrity_signature", None)
        _, expected = sign_payload(manual_grade)
        manual_grade_integrity = bool(sig and hmac.compare_digest(sig, expected))
        manual_grade["integrity_signature"] = sig
    if submission and manual_grade:
        score = submission["score"]
        score["quality"] = manual_grade["quality"]
        score["quality_comment"] = manual_grade["comment"]
        score["quality_grader"] = manual_grade.get("examiner_name")
        score["quality_at"] = manual_grade.get("at")
        score["total"] = round((score.get("auto_subtotal") or 0) + manual_grade["quality"], 1)
    elif submission:
        submission["score"]["total"] = None
    return {
        "id": sid, "is_mock": bool(r["is_mock"]), "candidate_name": r["candidate_name"], "task": public_task(task),
        "task_version": task["version"],
        "exam_code": r["exam_code"], "status": r["status"], "created_at": r["created_at"],
        "started_at": r["joined_at"] or r["created_at"],
        "duration_minutes": r["duration_minutes"], "ai_limit": r["ai_limit"], "ai_used": ai_used,
        "deadline_at": effective_deadline(r), "remaining_seconds": remaining_seconds(r),
        "revision": r["revision"], "auto_submitted": bool(r["auto_submitted"]),
        "files": files, "directories": json.loads(r["workspace_dirs"] or "[]"), "notes": r["notes"],
        "last_result": json.loads(r["last_result"]) if r["last_result"] else None,
        "training_summary": training_summary,
        "submission": submission,
        "manual_grade": manual_grade,
        "diff": "\n".join(edits), "events": events,
        **agent_status(),
        "docker_available": bool(shutil.which("docker")),
        "audit_integrity": verify_event_chain(sid),
        "submission_integrity": submission_integrity,
        "manual_grade_integrity": manual_grade_integrity,
        "repository_available": (repo_path(sid) / ".git").exists(),
    }


class SaveFile(BaseModel):
    path: str
    content: str = Field(max_length=1_000_000)
    revision: int | None = Field(default=None, ge=0)


class RestoreVersion(BaseModel):
    path: str


class CreateFolder(BaseModel):
    path: str = Field(min_length=1, max_length=240)


class Notes(BaseModel):
    text: str = Field(max_length=10_000)


class AgentPrompt(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)


class TerminalCommand(BaseModel):
    command: str = Field(min_length=1, max_length=500)
    cwd: str = Field(default="", max_length=240)


class CreateSession(BaseModel):
    candidate_name: str = Field(default="未命名候选人", min_length=1, max_length=60)


class CreateExam(BaseModel):
    task_id: str = Field(default=next(t["id"] for t in TASKS if not is_mock_task(t)), min_length=1, max_length=80)
    task_version: int | None = Field(default=None, ge=1)
    duration_minutes: int = Field(default=60, ge=5, le=480)
    ai_limit: int = Field(default=10, ge=0, le=100)
    candidate_user_ids: list[str] = Field(default_factory=list, max_length=500)
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    max_attempts: int = Field(default=1, ge=1, le=10)


class ExamControl(BaseModel):
    action: str = Field(pattern=r"^(pause|resume|revoke|end|extend)$")
    minutes: int | None = Field(default=None, ge=1, le=240)


class JoinExam(BaseModel):
    schedule_id: str | None = Field(default=None, max_length=64)
    exam_code: str = Field(min_length=4, max_length=12)
    candidate_name: str | None = Field(default=None, max_length=60)


class RegisterAccount(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_\-]+$")
    display_name: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(pattern=r"^(candidate|examiner)$")
    locale: str = Field(default="zh-CN", pattern=r"^(zh-CN|en)$")


class LoginAccount(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class LocaleUpdate(BaseModel):
    locale: str = Field(pattern=r"^(zh-CN|en)$")


class AdminAccountUpdate(BaseModel):
    role: Literal["candidate", "examiner", "admin"] | None = None
    status: Literal["active", "pending", "rejected", "disabled"] | None = None
    permissions: list[str] | None = Field(default=None, max_length=len(EXAMINER_PERMISSIONS))


class AdminPasswordReset(BaseModel):
    password: str = Field(min_length=8, max_length=128)


def login_key(request, username):
    host = request.client.host if request.client else "unknown"
    return f"{host}:{username.strip().lower()}"


def check_login_rate(key):
    cutoff = time.monotonic() - LOGIN_WINDOW_SECONDS
    with LOGIN_FAILURES_LOCK:
        attempts = [stamp for stamp in LOGIN_FAILURES.get(key, []) if stamp > cutoff]
        LOGIN_FAILURES[key] = attempts
        if len(attempts) >= LOGIN_MAX_FAILURES:
            raise HTTPException(429, "登录失败次数过多，请五分钟后再试")


def record_login_failure(key):
    with LOGIN_FAILURES_LOCK:
        LOGIN_FAILURES.setdefault(key, []).append(time.monotonic())


@app.get("/login")
def login_page(request: Request):
    user = current_user(request, required=False)
    if user:
        return RedirectResponse(home_for(user["role"]))
    return FileResponse(ROOT / "static" / "login.html")


@app.post("/api/auth/register")
def register(data: RegisterAccount, response: Response):
    username = data.username.strip()
    display_name = data.display_name.strip()
    if not display_name:
        raise HTTPException(422, "请填写姓名")
    validate_password(data.password)
    salt, digest = password_digest(data.password)
    user_id = str(uuid.uuid4())
    status = "pending" if data.role == "examiner" else "active"
    with db() as conn:
        # Let the case-insensitive unique constraint arbitrate concurrent registrations.
        inserted = conn.execute("""INSERT INTO users
            (id,username,display_name,password_hash,password_salt,role,created_at,locale,status)
            VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
            (user_id, username, display_name, digest, salt, data.role, now(), data.locale, status))
        if inserted.rowcount != 1:
            raise HTTPException(409, "用户名已注册，请直接登录")
        if status == "active":
            create_login(conn, user_id, response)
        else:
            response.status_code = 202
            response.delete_cookie(AUTH_COOKIE)
            response.delete_cookie(CSRF_COOKIE)
    return {"id": user_id, "username": username, "display_name": display_name,
            "role": data.role, "locale": data.locale, "status": status,
            "redirect": home_for(data.role) if status == "active" else None,
            "message": "考官注册已提交，请等待管理员审批" if status == "pending" else None}


@app.post("/api/auth/login")
def login(data: LoginAccount, response: Response, request: Request):
    key = login_key(request, data.username)
    check_login_rate(key)
    with db() as conn:
        user = conn.execute("SELECT * FROM users WHERE LOWER(username)=LOWER(?)",
                            (data.username.strip(),)).fetchone()
        if not user:
            record_login_failure(key)
            raise HTTPException(404, "账号不存在，请先注册")
        _, digest = password_digest(data.password, user["password_salt"])
        if not hmac.compare_digest(digest, user["password_hash"]):
            record_login_failure(key)
            raise HTTPException(401, "用户名或密码错误")
        if user["status"] != "active":
            messages = {"pending": "考官注册正在等待管理员审批", "rejected": "考官注册申请未通过审批",
                        "disabled": "账号已停用，请联系管理员"}
            raise HTTPException(403, messages.get(user["status"], "账号当前不可用"))
        create_login(conn, user["id"], response)
    with LOGIN_FAILURES_LOCK:
        LOGIN_FAILURES.pop(key, None)
    result = public_user(user)
    result["redirect"] = home_for(user["role"])
    return result


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(AUTH_COOKIE, "")
    if token:
        with db() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE token_hash=?",
                         (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie(AUTH_COOKIE)
    response.delete_cookie(CSRF_COOKIE)
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    from ssh_pool import permitted
    user = public_user(current_user(request))
    if permitted(user):
        user["ssh_admin"] = True
    if model_manager.permitted(user):
        user["model_admin"] = True
    return user


@app.put("/api/auth/locale")
def update_locale(data: LocaleUpdate, request: Request):
    user = current_user(request)
    with db() as conn:
        conn.execute("UPDATE users SET locale=? WHERE id=?", (data.locale, user["id"]))
    return {"ok": True, "locale": data.locale}


@app.get("/")
def index(request: Request):
    user = current_user(request, required=False)
    if not user:
        return RedirectResponse("/login")
    if user["role"] != "candidate":
        return RedirectResponse(home_for(user["role"]))
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/examiner")
def examiner_index(request: Request):
    user = current_user(request, required=False)
    if not user:
        return RedirectResponse("/login")
    if user["role"] not in ("examiner", "admin"):
        return RedirectResponse("/")
    return FileResponse(ROOT / "static" / "examiner.html")


@app.get("/question-bank")
def question_bank_page(request: Request):
    require_permission(request, "manage_tasks")
    return FileResponse(ROOT / "static" / "question-bank.html")


@app.get("/admin")
def admin_index(request: Request):
    user = current_user(request, required=False)
    if not user:
        return RedirectResponse("/login")
    if user["role"] != "admin":
        return RedirectResponse(home_for(user["role"]))
    return FileResponse(ROOT / "static" / "admin.html")


def admin_user_view(row):
    return {**public_user(row), "created_at": row["created_at"]}


def admin_change(conn, actor, target, action, detail):
    conn.execute("INSERT INTO admin_audit (id,actor_id,target_id,action,at,detail) VALUES(?,?,?,?,?,?)",
                 (str(uuid.uuid4()), actor, target, action, now(), json.dumps(detail, ensure_ascii=False)))


def locked_admin_target(conn, actor_id, target_id):
    lock_accounts(conn)
    actor = conn.execute("SELECT * FROM users WHERE id=?", (actor_id,)).fetchone()
    if not actor or actor["role"] != "admin" or actor["status"] != "active":
        raise HTTPException(403, "管理员权限已失效")
    if actor_id == target_id:
        raise HTTPException(409, "不能修改或停用自己的管理员账号")
    target = conn.execute("SELECT * FROM users WHERE id=?", (target_id,)).fetchone()
    if not target:
        raise HTTPException(404, "账号不存在")
    return target


@app.get("/api/admin/users")
def admin_users(request: Request):
    require_role(request, "admin")
    with db() as conn:
        users = conn.execute("SELECT * FROM users ORDER BY created_at DESC, id").fetchall()
    return {"users": [admin_user_view(row) for row in users], "permissions": EXAMINER_PERMISSIONS}


@app.patch("/api/admin/users/{user_id}")
def admin_update_user(user_id: str, data: AdminAccountUpdate, request: Request):
    actor = require_role(request, "admin")
    if data.permissions is not None and (len(set(data.permissions)) != len(data.permissions)
                                        or not set(data.permissions) <= set(EXAMINER_PERMISSIONS)):
        raise HTTPException(422, "权限列表无效")
    with db() as conn:
        target = locked_admin_target(conn, actor["id"], user_id)
        role = data.role or target["role"]
        status = data.status or target["status"]
        if data.role and role != "examiner" and data.status is None and status in ("pending", "rejected"):
            status = "active"
        if status in ("pending", "rejected") and role != "examiner":
            raise HTTPException(422, "审批状态仅适用于考官账号")
        if data.permissions is not None and role != "examiner":
            raise HTTPException(422, "仅考官支持单项权限分配")
        permissions = (data.permissions if data.permissions is not None else
                       permissions_for(target) if target["role"] == "examiner" else list(EXAMINER_PERMISSIONS))
        encoded = json.dumps(permissions) if role == "examiner" else None
        conn.execute("UPDATE users SET role=?,status=?,permissions=? WHERE id=?", (role, status, encoded, user_id))
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        before, after = admin_user_view(target), admin_user_view(row)
        if before != after:
            conn.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))
            admin_change(conn, actor["id"], user_id, "account_updated", {"before": before, "after": after})
    return after


@app.post("/api/admin/users/{user_id}/reset-password")
def admin_reset_password(user_id: str, data: AdminPasswordReset, request: Request):
    actor = require_role(request, "admin")
    validate_password(data.password)
    salt, digest = password_digest(data.password)
    with db() as conn:
        locked_admin_target(conn, actor["id"], user_id)
        conn.execute("UPDATE users SET password_hash=?,password_salt=? WHERE id=?", (digest, salt, user_id))
        conn.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))
        admin_change(conn, actor["id"], user_id, "password_reset", {})
    return {"ok": True}


@app.get("/api/admin/audit")
def admin_audit_log(request: Request):
    require_role(request, "admin")
    with db() as conn:
        rows = conn.execute("""SELECT a.*, u.username AS actor_username, t.username AS target_username
            FROM admin_audit a LEFT JOIN users u ON u.id=a.actor_id LEFT JOIN users t ON t.id=a.target_id
            ORDER BY a.at DESC, a.id DESC LIMIT 200""").fetchall()
    return [{**dict(row), "detail": json.loads(row["detail"])} for row in rows]


@app.get("/api/health")
def health():
    return {"ok": True, "docker_available": bool(shutil.which("docker")),
            "database_backend": "postgresql" if USING_POSTGRES else "sqlite",
            "test_queue_backend": TEST_QUEUE_BACKEND,
            **agent_status()}


@app.post("/api/admin/backup")
def create_backup(request: Request):
    require_permission(request, "backup")
    backup_dir = DB_PATH.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    if USING_POSTGRES:
        target = backup_dir / f"exam-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
        payload = {}
        with db() as conn:
            for table in ("users", "auth_sessions", "question_tasks", "question_task_versions",
                          "sessions", "events", "test_jobs", "training_jobs", "training_workers", "admin_audit"):
                payload[table] = list(conn.execute(f"SELECT * FROM {table}").fetchall())
        target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        target.chmod(0o600)
        return {"ok": True, "file": target.name, "bytes": target.stat().st_size,
                "note": "生产环境还应配置 pg_dump、training_artifacts 目录与异地备份"}
    target = backup_dir / f"exam-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.db"
    source = db()
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    target.chmod(0o600)
    return {"ok": True, "file": target.name, "bytes": target.stat().st_size,
            "note": "训练产物需另行备份 training_artifacts 目录"}


def catalog_view(task):
    data = public_task(task)
    if data.get("repository"):
        data["file_count"] = len(data.pop("starter"))
        data.pop("assets", None)
    return data


@app.get("/api/tasks")
def tasks(request: Request, role: str | None = None, level: str | None = None, type: str | None = None):
    user = current_user(request)
    if user["role"] != "candidate" and not can(user, "manage_tasks", "manage_exams", "grade_exams"):
        raise HTTPException(403, "当前账号没有题库访问权限")
    result = task_catalog(summary=True)
    if role:
        result = [t for t in result if t["role"] == role]
    if level:
        result = [t for t in result if t["level"] == level]
    if type:
        result = [t for t in result if t["type"] == type]
    if user["role"] == "candidate":
        return [{key: t[key] for key in ("id", "role", "level", "type", "version", "runtime", "image") if key in t} for t in result]
    return result


@app.get("/api/tasks/recommend")
def recommend(request: Request, role: str = ""):
    require_permission(request, "manage_exams")
    return recommend_tasks(role, task_catalog(summary=True))


@app.get("/api/admin/tasks")
def admin_task_catalog(request: Request):
    require_permission(request, "manage_tasks")
    return task_catalog(include_archived=True, mock=None)


@app.post("/api/admin/tasks")
def create_task(data: dict, request: Request):
    user = require_permission(request, "manage_tasks")
    return save_new_task(data, user["id"])


@app.put("/api/admin/tasks/{task_id}")
def update_task(task_id: str, data: dict, request: Request):
    user = require_permission(request, "manage_tasks")
    return save_new_task(data, user["id"], expected_id=task_id)


@app.post("/api/admin/tasks/{task_id}/archive")
def archive_task(task_id: str, request: Request):
    require_permission(request, "manage_tasks")
    with db() as conn:
        result = conn.execute("UPDATE question_tasks SET active=0,updated_at=? WHERE task_id=?",
                              (now(), task_id))
        if result.rowcount != 1:
            raise HTTPException(404, "题目不存在")
    return {"ok": True}


@app.post("/api/admin/tasks/{task_id}/restore")
def restore_task(task_id: str, request: Request):
    require_permission(request, "manage_tasks")
    with db() as conn:
        result = conn.execute("UPDATE question_tasks SET active=1,updated_at=? WHERE task_id=?",
                              (now(), task_id))
        if result.rowcount != 1:
            raise HTTPException(404, "题目不存在")
    return {"ok": True}


@app.get("/api/sessions")
def list_sessions(request: Request):
    require_permission(request, "manage_exams", "grade_exams")
    with db() as conn:
        rows = conn.execute("""SELECT s.id,s.candidate_name,s.exam_code,s.duration_minutes,s.ai_limit,
            s.created_at,s.joined_at,s.status,s.last_result,s.submission,
            COUNT(e.id) AS event_count,MAX(e.at) AS updated_at
            FROM sessions s LEFT JOIN events e ON e.session_id=s.id WHERE s.is_mock=0
            GROUP BY s.id ORDER BY s.created_at DESC""").fetchall()
    result = []
    for row in rows:
        test = json.loads(row["last_result"]) if row["last_result"] else None
        submission = json.loads(row["submission"]) if row["submission"] else None
        result.append({
            "id": row["id"], "candidate_name": row["candidate_name"], "exam_code": row["exam_code"],
            "created_at": row["created_at"], "updated_at": row["updated_at"] or row["created_at"],
            "started_at": row["joined_at"] or row["created_at"], "status": row["status"],
            "duration_minutes": row["duration_minutes"], "ai_limit": row["ai_limit"],
            "event_count": row["event_count"],
            "last_result": test, "submission": submission,
        })
    return result


@app.get("/api/candidates")
def candidate_records(request: Request):
    require_permission(request, "view_candidates")
    with db() as conn:
        users = conn.execute("SELECT id,username,display_name,created_at,status FROM users WHERE role='candidate' ORDER BY created_at DESC").fetchall()
        rows = conn.execute("""SELECT id,user_id,task_id,task_version,exam_code,status,created_at,joined_at,submission
            FROM sessions WHERE is_mock=0 AND user_id IS NOT NULL ORDER BY created_at DESC""").fetchall()
    by_user = {}
    for row in rows:
        task = task_for(row["task_id"], row["task_version"])
        by_user.setdefault(row["user_id"], []).append({
            "id": row["id"], "exam_code": row["exam_code"], "status": row["status"],
            "created_at": row["created_at"], "started_at": row["joined_at"],
            "submitted_at": json.loads(row["submission"])["at"] if row["submission"] else None,
            "task_title": task["title"], "task_role": task["role"],
        })
    return [{**dict(user), "attended": bool(by_user.get(user["id"])),
             "exam_count": len(by_user.get(user["id"], [])), "exams": by_user.get(user["id"], [])}
            for user in users]


@app.get("/api/candidates/eligible")
def eligible_candidates(request: Request):
    """Minimal candidate identity data for assigning a newly created exam."""
    require_permission(request, "manage_exams")
    with db() as conn:
        rows = conn.execute("""SELECT id,username,display_name FROM users
            WHERE role='candidate' AND status='active' ORDER BY display_name,username""").fetchall()
    return [dict(row) for row in rows]


def entry_state(template, current):
    if template["revoked_at"]:
        return "revoked"
    if template["valid_until"] and current >= parse_time(template["valid_until"]):
        return "expired"
    if template["valid_from"] and current < parse_time(template["valid_from"]):
        return "upcoming"
    return "available"


def check_entry(template, uid):
    if not template:
        raise HTTPException(404, "考试码不存在，请联系考官确认")
    assigned = json.loads(template["assigned_user_ids"] or "[]")
    if assigned and uid not in assigned:
        raise HTTPException(403, "你不在该考试的指定考生名单中")
    state = entry_state(template, datetime.now(timezone.utc))
    if state == "upcoming":
        raise HTTPException(403, "考试尚未到可进入时间")
    if state in ("revoked", "expired"):
        raise HTTPException(410, "该考试码已被撤销" if state == "revoked" else "考试码已过期")


@app.get("/api/my/exams")
def my_exams(request: Request):
    uid = require_role(request, "candidate")["id"]
    with db() as conn:
        rows = conn.execute("""SELECT id, status, created_at, joined_at, exam_template_id,
            duration_minutes, valid_from, valid_until, revoked_at, assigned_user_ids,
            max_attempts, deadline_at FROM sessions
            WHERE is_mock=0 AND (status='waiting' OR user_id=?) ORDER BY created_at,id""", (uid,)).fetchall()
    templates = {r["id"]: r for r in rows if r["status"] == "waiting"}
    attempts = {}
    items = []
    current = datetime.now(timezone.utc)

    def add(row, template, state, number):
        items.append({"id": row["id"], "exam_id": template["id"], "status": state,
                      "created_at": row["created_at"], "started_at": row["joined_at"],
                      "valid_from": template["valid_from"], "valid_until": template["valid_until"],
                      "duration_minutes": row["duration_minutes"], "attempt": number,
                      "deadline_at": row["deadline_at"] if state == "active" else None})

    for row in rows:
        state = row["status"]
        if state == "waiting":
            continue
        tid = row["exam_template_id"] or row["id"]
        template = templates.get(tid, row)
        attempts[tid] = attempts.get(tid, 0) + 1
        if state == "active" and remaining_seconds(row) <= 0:
            state = enforce_deadline(row["id"])["status"]
        if state != "submitted":
            window = entry_state(template, current)
            if window != "available":
                state = window
            elif tid not in templates:
                state = "standalone"
        add(row, template, state, attempts[tid])
    for tid, template in templates.items():
        assigned = json.loads(template["assigned_user_ids"] or "[]")
        used = attempts.get(tid, 0)
        if uid not in assigned and (assigned or not used):
            continue
        if used < template["max_attempts"]:
            add(template, template, entry_state(template, current), used + 1)
    return sorted(items, key=lambda x: x["created_at"], reverse=True)


def candidate_result(row):
    submission = json.loads(row["submission"])
    auto = submission["score"]["auto_subtotal"]
    manual = json.loads(row["manual_grade"]) if row["manual_grade"] else None
    return {"status": "submitted", "score": round(auto + manual["quality"], 1) if manual else auto,
            "final": manual is not None}


@app.get("/api/my/exams/{sid}/score")
def my_score(sid: str, request: Request):
    row, _ = authorize_session(request, sid, allow_result=True)
    if row["is_mock"] or row["status"] != "submitted":
        raise HTTPException(409, "该场考试暂无成绩")
    return candidate_result(row)


@app.post("/api/my/exams/{sid}/leave")
def leave_exam(sid: str, request: Request, response: Response):
    authorize_session(request, sid, allow_result=True)
    response.delete_cookie(f"exam_{sid}", path="/")
    return {"ok": True}


def new_exam_code(conn):
    for _ in range(10):
        code = secrets.token_hex(4).upper()
        if not conn.execute("SELECT 1 FROM sessions WHERE exam_code=?", (code,)).fetchone():
            return code
    raise HTTPException(500, "无法生成考试码，请重试")


@app.post("/api/exams")
def create_exam(data: CreateExam, request: Request):
    user = require_permission(request, "manage_exams")
    task = task_for(data.task_id, data.task_version, require_active=True)
    if is_mock_task(task) or (data.task_version and is_mock_task(task_for(data.task_id))):
        raise HTTPException(422, "初级题仅用于模拟考试，请选择正式题目")
    sid = str(uuid.uuid4())
    with db() as conn:
        code = new_exam_code(conn)
        if data.valid_from and data.valid_until and data.valid_until <= data.valid_from:
            raise HTTPException(422, "考试结束时间必须晚于开始时间")
        if data.candidate_user_ids:
            placeholders = ",".join("?" for _ in data.candidate_user_ids)
            count = conn.execute(f"SELECT COUNT(*) AS count FROM users WHERE role='candidate' AND status='active' AND id IN ({placeholders})",
                                 data.candidate_user_ids).fetchone()["count"]
            if count != len(set(data.candidate_user_ids)):
                raise HTTPException(422, "指定的考生账号中包含无效项")
        conn.execute("""INSERT INTO sessions
            (id,task_id,created_at,status,files,notes,last_result,submission,candidate_name,
             exam_code,duration_minutes,ai_limit,joined_at,created_by_user_id,valid_from,valid_until,
             max_attempts,assigned_user_ids,task_version)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, data.task_id, now(), "waiting", json.dumps(task["starter"], ensure_ascii=False), "", None, None,
             "等待候选人", code, data.duration_minutes, data.ai_limit, None, user["id"],
             data.valid_from.isoformat() if data.valid_from else None,
             data.valid_until.isoformat() if data.valid_until else None, data.max_attempts,
             json.dumps(list(dict.fromkeys(data.candidate_user_ids))), task["version"]))
        event(conn, sid, "exam_created", {"task_id": data.task_id, "task_version": task["version"],
                                           "duration_minutes": data.duration_minutes,
                                           "ai_limit": data.ai_limit, "exam_code": code})
    return session_view(sid)


@app.get("/api/exams/{exam_code}/preview")
def preview_exam(exam_code: str, request: Request):
    user = require_role(request, "candidate")
    code = exam_code.strip().upper()
    with db() as conn:
        r = conn.execute(
            "SELECT * FROM sessions "
            "WHERE exam_code=? AND status='waiting' ORDER BY created_at LIMIT 1",
            (code,),
        ).fetchone()
    check_entry(r, user["id"])
    with db() as conn:
        attempts = conn.execute("SELECT COUNT(*) AS count FROM sessions WHERE exam_template_id=? AND user_id=?",
                                (r["id"], user["id"])).fetchone()["count"]
    if attempts >= r["max_attempts"]:
        raise HTTPException(409, "已达到该考试的最大参加次数")
    task = task_for(r["task_id"], r["task_version"])
    return {
        "exam_code": code,
        "pending_count": 1,
        "task": {"role": task["role"]},
        "duration_minutes": r["duration_minutes"],
        "ai_limit": r["ai_limit"],
    }


@app.post("/api/exams/join")
def join_exam(data: JoinExam, request: Request, response: Response):
    user = require_role(request, "candidate")
    code = data.exam_code.strip().upper()
    name = user["display_name"]

    def enter(sid):
        response.set_cookie(f"exam_{sid}", exam_grant(request, sid), httponly=True,
                            secure=AUTH_SECURE_COOKIE, samesite="strict")
        return session_view(sid, candidate=True)

    with db() as conn:
        if not USING_POSTGRES:
            conn.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if USING_POSTGRES else ""
        r = conn.execute("SELECT * FROM sessions WHERE exam_code=? AND status='waiting' LIMIT 1" + lock,
                         (code,)).fetchone()
        check_entry(r, user["id"])
        resuming = bool(data.schedule_id and data.schedule_id != r["id"])
        if resuming:
            attempt = conn.execute("""SELECT * FROM sessions WHERE id=? AND exam_template_id=?
                AND user_id=? AND is_mock=0""", (data.schedule_id, r["id"], user["id"])).fetchone()
            if not attempt:
                raise HTTPException(403, "考试码与所选场次不匹配")
            if attempt["status"] != "active" or remaining_seconds(attempt) <= 0:
                raise HTTPException(409, "本次作答已暂停或结束")
            sid = attempt["id"]
        else:
            attempts = conn.execute("SELECT COUNT(*) AS count FROM sessions WHERE exam_template_id=? AND user_id=?",
                                    (r["id"], user["id"])).fetchone()["count"]
            if attempts >= r["max_attempts"]:
                raise HTTPException(409, "已达到该考试的最大参加次数")
            task = task_for(r["task_id"], r["task_version"])
            started_at = now()
            deadline_at = (datetime.now(timezone.utc) + timedelta(minutes=r["duration_minutes"])).isoformat(timespec="seconds")
            sid = str(uuid.uuid4())
            conn.execute("""INSERT INTO sessions
                (id,task_id,created_at,status,files,notes,last_result,submission,candidate_name,
                 exam_code,duration_minutes,ai_limit,joined_at,user_id,created_by_user_id,exam_template_id,deadline_at,task_version)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (sid, r["task_id"], started_at, "active", r["files"], "", None, None,
                 name, r["exam_code"], r["duration_minutes"], r["ai_limit"], started_at,
                 user["id"], r["created_by_user_id"], r["id"], deadline_at, r["task_version"]))
            event(conn, sid, "exam_started", {"title": task["title"], "candidate_name": name,
                                               "exam_template_id": r["id"]})
    if not resuming:
        init_session_repo(sid, json.loads(r["files"]))
    return enter(sid)


@app.post("/api/sessions")
def create_session(request: Request, data: CreateSession | None = None):
    user = require_role(request, "candidate")
    pool = task_catalog()
    if not pool:
        raise HTTPException(409, "暂无可用的正式题目")
    return start_individual_session(user, pool[0], mock=False)


@app.post("/api/mock-exams")
def start_mock_exam(request: Request):
    user = require_role(request, "candidate")
    pool = task_catalog(mock=True)
    if not pool:
        raise HTTPException(409, "暂无可用的模拟题，请稍后再试")
    return start_individual_session(user, secrets.choice(pool), mock=True)


def start_individual_session(user, task, *, mock):
    sid = str(uuid.uuid4())
    candidate_name = user["display_name"]
    with db() as conn:
        conn.execute("""INSERT INTO sessions
            (id,task_id,created_at,status,files,notes,last_result,submission,candidate_name,
             duration_minutes,ai_limit,joined_at,user_id,task_version,is_mock)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, task["id"], now(), "active", json.dumps(task["starter"], ensure_ascii=False), "", None, None,
             candidate_name, task["duration_minutes"], 10, now(), user["id"], task["version"], int(mock)))
        event(conn, sid, "exam_started", {"title": task["title"], "candidate_name": candidate_name})
    init_session_repo(sid, task["starter"])
    return session_view(sid)


@app.get("/api/sessions/{sid}")
def read_session(sid: str, request: Request):
    _, user = authorize_session(request, sid, examiner_read=True, allow_result=True)
    return session_view(sid, candidate=user["role"] == "candidate")


@app.post("/api/exams/{sid}/control")
def control_exam(sid: str, data: ExamControl, request: Request):
    user = require_permission(request, "manage_exams")
    r = row_or_404(sid)
    if r["is_mock"]:
        raise HTTPException(403, "模拟考试不参与正式考务和评分")
    if user["role"] != "admin" and r["created_by_user_id"] and r["created_by_user_id"] != user["id"]:
        raise HTTPException(403, "只能管理自己创建的考试")
    with db() as conn:
        if data.action == "revoke":
            if r["status"] != "waiting": raise HTTPException(409, "只能撤销尚未开始的考试入口")
            conn.execute("UPDATE sessions SET revoked_at=? WHERE id=?", (now(), sid))
        elif data.action == "pause":
            if r["status"] != "active": raise HTTPException(409, "只能暂停进行中的考试")
            conn.execute("UPDATE sessions SET status='paused',paused_at=?,pause_remaining_seconds=? WHERE id=?",
                         (now(), remaining_seconds(r), sid))
        elif data.action == "resume":
            if r["status"] != "paused": raise HTTPException(409, "该考试未暂停")
            deadline = datetime.now(timezone.utc) + timedelta(seconds=r["pause_remaining_seconds"] or 0)
            conn.execute("UPDATE sessions SET status='active',paused_at=NULL,deadline_at=? WHERE id=?",
                         (deadline.isoformat(timespec="seconds"), sid))
        elif data.action == "extend":
            if r["status"] not in ("active", "paused"): raise HTTPException(409, "该考试不能延时")
            seconds = data.minutes * 60
            if r["status"] == "paused":
                conn.execute("UPDATE sessions SET pause_remaining_seconds=pause_remaining_seconds+? WHERE id=?", (seconds, sid))
            else:
                deadline = (parse_time(r["deadline_at"]) or datetime.now(timezone.utc)) + timedelta(seconds=seconds)
                conn.execute("UPDATE sessions SET deadline_at=? WHERE id=?", (deadline.isoformat(timespec="seconds"), sid))
        event(conn, sid, "exam_controlled", {"action": data.action, "minutes": data.minutes})
    if data.action == "end":
        finalize_submission(sid, automatic=True, reason="examiner_ended")
    return session_view(sid)


@app.get("/api/sessions/{sid}/versions")
def code_versions(sid: str, request: Request):
    authorize_session(request, sid, examiner_read=True)
    root = repo_path(sid)
    if not (root / ".git").exists():
        return []
    output = git_run(sid, "log", "--format=%H%x1f%h%x1f%cI%x1f%s", "--all")
    return [{"commit": parts[0], "short": parts[1], "at": parts[2], "message": parts[3]}
            for line in output.splitlines() if len(parts := line.split("\x1f", 3)) == 4]


@app.get("/api/sessions/{sid}/versions/{commit_id}")
def code_version(sid: str, commit_id: str, path: str, request: Request):
    r, _ = authorize_session(request, sid, examiner_read=True)
    task = task_for(r["task_id"], r["task_version"])
    files = json.loads(r["files"])
    if not is_editable_file_path(task, path) or path not in files or not re.fullmatch(r"[0-9a-f]{7,40}", commit_id):
        raise HTTPException(400, "无效的代码版本或文件")
    root = repo_path(sid)
    if not (root / ".git").exists():
        raise HTTPException(404, "该考试没有代码版本记录")
    try:
        result = git_run(sid, "show", f"{commit_id}:{path}")
    except RuntimeError:
        raise HTTPException(404, "代码版本不存在")
    return {"commit": commit_id, "path": path, "content": result}


@app.post("/api/sessions/{sid}/versions/{commit_id}/restore")
def restore_version(sid: str, commit_id: str, data: RestoreVersion, request: Request):
    """把单个可编辑文件回退到指定提交的版本，并生成一条新的回退提交。"""
    r, _ = authorize_session(request, sid)
    r = require_active(r)
    task = task_for(r["task_id"], r["task_version"])
    files = json.loads(r["files"])
    if (not is_editable_file_path(task, data.path) or data.path not in files
            or not re.fullmatch(r"[0-9a-f]{7,40}", commit_id)):
        raise HTTPException(400, "无效的代码版本或文件")
    root = repo_path(sid)
    if not (root / ".git").exists():
        raise HTTPException(404, "该考试没有代码版本记录")
    try:
        restored = git_run(sid, "show", f"{commit_id}:{data.path}")
    except RuntimeError:
        raise HTTPException(404, "该版本不包含此文件")
    old = files[data.path]
    if restored == old:
        return {"ok": True, "revision": r["revision"], "files": files, "unchanged": True}
    diff = list(difflib.unified_diff(old.splitlines(), restored.splitlines(), lineterm=""))
    added = sum(1 for x in diff if x.startswith("+") and not x.startswith("+++"))
    removed = sum(1 for x in diff if x.startswith("-") and not x.startswith("---"))
    files[data.path] = restored
    with db() as conn:
        conn.execute("UPDATE sessions SET files=?,revision=revision+1 WHERE id=?",
                     (json.dumps(files, ensure_ascii=False), sid))
        event(conn, sid, "code_edited", {"path": data.path, "added": added, "removed": removed,
                                          "created": False, "restored": True, "from_commit": commit_id[:7],
                                          "diff": "\n".join(diff)[:6000]})
    commit_session_file(sid, data.path, restored, message=f"回退到版本 {commit_id[:7]}：{data.path}")
    current = row_or_404(sid)
    return {"ok": True, "revision": current["revision"],
            "files": json.loads(current["files"]), "unchanged": False}


def workspace_root(task):
    return PurePosixPath("repo") if task.get("repository") else PurePosixPath(task["editable"][0]).parent


def validate_workspace_path(task, raw_path):
    if not isinstance(raw_path, str) or not raw_path or len(raw_path) > 240 or "\\" in raw_path:
        raise HTTPException(422, "无效的工作区路径")
    if expert_runtime.profile(task) and raw_path not in task["editable"]:
        raise HTTPException(422, "专家题仅能修改题目列出的源码与报告")
    path = PurePosixPath(raw_path)
    root = workspace_root(task)
    parts = path.parts
    if (path.is_absolute() or raw_path != path.as_posix() or len(parts) > (20 if task.get("repository") else 8)
            or any(part in ("", ".", "..") or part.startswith(".")
                   or re.search(r"[\x00-\x1f]", part) for part in parts)
            or len(parts) <= len(root.parts) or parts[:len(root.parts)] != root.parts):
        raise HTTPException(422, "文件和文件夹只能创建在源码目录中")
    return path.as_posix()


def is_editable_file_path(task, path):
    if path in task["editable"]:
        return True
    if path in task["starter"]:
        return False
    try:
        return validate_workspace_path(task, path) == path
    except HTTPException:
        return False


def workspace_directories(task, path, include_self=False):
    parts = PurePosixPath(path).parts
    root_depth = len(workspace_root(task).parts)
    stop = len(parts) + (1 if include_self else 0)
    return [PurePosixPath(*parts[:depth]).as_posix()
            for depth in range(root_depth + 1, stop)]


@app.put("/api/sessions/{sid}/file")
def save_file(sid: str, data: SaveFile, request: Request):
    r, _ = authorize_session(request, sid)
    r = require_active(r)
    if data.revision is not None and data.revision != r["revision"]:
        raise HTTPException(409, detail={"message": "服务器上已有更新版本，请先合并再保存", "revision": r["revision"],
                                         "files": json.loads(r["files"])})
    task = task_for(r["task_id"], r["task_version"])
    if not expert_runtime.profile(task) and len(data.content) > 300_000:
        raise HTTPException(422, "文件超过原有 300000 字符上限")
    if data.path in task["starter"] and data.path not in task["editable"]:
        raise HTTPException(403, "该文件只读")
    path = validate_workspace_path(task, data.path)
    if path in json.loads(r["workspace_dirs"] or "[]"):
        raise HTTPException(409, "该路径已被文件夹占用")
    files = json.loads(r["files"])
    path_parts = PurePosixPath(path).parts
    if any(PurePosixPath(*path_parts[:depth]).as_posix() in files
           for depth in range(1, len(path_parts))):
        raise HTTPException(409, "文件路径的上级目录已被文件占用")
    created = path not in files
    old = files.get(path, "")
    if created or old != data.content:
        files[path] = data.content
        directories = list(dict.fromkeys(
            json.loads(r["workspace_dirs"] or "[]") + workspace_directories(task, path)
        ))
        diff = list(difflib.unified_diff(old.splitlines(), data.content.splitlines(), lineterm=""))
        added = sum(1 for x in diff if x.startswith("+") and not x.startswith("+++"))
        removed = sum(1 for x in diff if x.startswith("-") and not x.startswith("---"))
        with db() as conn:
            conn.execute("UPDATE sessions SET files=?,workspace_dirs=?,revision=revision+1 WHERE id=?",
                         (json.dumps(files, ensure_ascii=False), json.dumps(directories, ensure_ascii=False), sid))
            event(conn, sid, "code_edited", {"path": data.path, "added": added,
                                             "removed": removed, "created": created,
                                             "diff": "\n".join(diff)[:6000]})
        commit_session_file(sid, data.path, data.content)
    current = row_or_404(sid)
    return {"ok": True, "revision": current["revision"],
            "directories": json.loads(current["workspace_dirs"] or "[]")}


@app.post("/api/sessions/{sid}/folders")
def create_workspace_folder(sid: str, data: CreateFolder, request: Request):
    r, _ = authorize_session(request, sid)
    r = require_active(r)
    task = task_for(r["task_id"], r["task_version"])
    path = validate_workspace_path(task, data.path)
    files = json.loads(r["files"])
    directories = json.loads(r["workspace_dirs"] or "[]")
    if path in files or path in directories:
        raise HTTPException(409, "文件夹已经存在")
    path_parts = PurePosixPath(path).parts
    if any(PurePosixPath(*path_parts[:depth]).as_posix() in files
           for depth in range(1, len(path_parts))):
        raise HTTPException(409, "文件夹路径的上级目录已被文件占用")
    directories = list(dict.fromkeys(directories + workspace_directories(task, path, include_self=True)))
    with db() as conn:
        conn.execute("UPDATE sessions SET workspace_dirs=?,revision=revision+1 WHERE id=?",
                     (json.dumps(directories, ensure_ascii=False), sid))
        event(conn, sid, "workspace_folder_created", {"path": path})
    current = row_or_404(sid)
    return {"ok": True, "revision": current["revision"], "directories": directories}


@app.put("/api/sessions/{sid}/notes")
def save_notes(sid: str, data: Notes, request: Request):
    r, _ = authorize_session(request, sid)
    require_active(r)
    if r["notes"] != data.text:
        with db() as conn:
            conn.execute("UPDATE sessions SET notes=? WHERE id=?", (data.text, sid))
            event(conn, sid, "analysis_updated", {"chars": len(data.text), "preview": data.text[:180]})
    return {"ok": True}


def demo_agent_reply(prompt):
    p = prompt.lower()
    if any(k in p for k in ("测试", "test", "复现", "失败")):
        return "【模拟 Agent】建议先运行单元测试记录失败用例，并比较期望结果与实际结果。重点关注 0.05 × 0.9 的十进制结果是否按 ROUND_HALF_UP 取整。修复后请重新运行完整测试。"
    if any(k in p for k in ("精度", "浮点", "decimal", "round")):
        return "【模拟 Agent】Python float 是二进制浮点表示，内建 round 通常使用 ties-to-even。可以考虑 Decimal(str(value))、quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)，并在计算前验证折扣及价格范围。请自行验证边界行为。"
    return "【模拟 Agent】先归纳需求与边界条件：空订单、非法折扣、负金额、0.05 打九折、超大金额。你可以先运行测试，形成假设后只修改核心函数，再用测试验证。此回复不代表实际调用了大模型。"


def qwen_http_error_detail(status):
    explanations = {
        400: "请检查请求参数和模型 ID。",
        401: "请检查令牌、有效期及接口地域，或联系模型管理员。",
        402: "请检查服务商账户余额。",
        403: "没有模型访问权限，请检查授权。",
        404: "请检查模型 ID 和 API 地址。",
        429: "请求过于频繁或触发限流，请稍后重试。",
    }
    fallback = "请检查模型配置。"
    if 300 <= status < 400:
        fallback = "接口发生重定向，已停止请求。请检查登录状态或代理。"
    return f"模型 API 返回 {status}：{explanations.get(status, fallback)}"


def extract_token_usage(usage):
    if not isinstance(usage, dict):
        return {}
    return {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
            if isinstance(usage.get(k), int)}


def build_agent_messages(prompt, code, notes, task):
    readme = task["starter"].get("README.md", "")
    return [
        {"role": "system", "content": (
            "你是 AI Coding 考试中的编程助手，擅长 Python 调试与代码理解。"
            "根据题目和候选人的当前代码回答问题，帮助形成假设、提出验证策略。"
            "不会自动执行测试、修改文件或访问候选人本地文件系统。"
            "不能声称已经执行未执行的代码。用中文简洁回答。")},
        {"role": "user", "content": f"题目要求:\n{readme[:2200]}\n当前代码:\n{code[:12000]}\n候选人分析:\n{notes[:1000]}\n问题:\n{prompt}"},
    ]


def sse_event(event_name, payload):
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def call_qwen(messages, max_tokens=900, json_mode=False, *, config=None):
    """Server-side OpenAI-compatible Chat Completions request (Qwen / DeepSeek).

    Deliberately no fallback to demo on API errors: failures are visible rather
    than being misrepresented as successful calls to a real model.
    """
    config = config or llm_settings()
    if not config["api_key"]:
        raise HTTPException(400, "未配置 API Key，请联系模型管理员。")
    headers = {"Authorization": f"Bearer {config['api_key']}"}
    payload, trust_env = model_manager.request_options(config, messages, max_tokens, False, json_mode)
    try:
        async with httpx.AsyncClient(timeout=45.0, trust_env=trust_env, follow_redirects=False) as client:
            response = await client.post(config["base_url"] + "/chat/completions", headers=headers, json=payload)
            if json_mode and response.status_code == 400:
                payload.pop("response_format", None)
                response = await client.post(config["base_url"] + "/chat/completions", headers=headers, json=payload)
            response.raise_for_status()
            body = response.json()
            answer = body["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("Empty model response")
            return answer[:24000], extract_token_usage(body.get("usage"))
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, qwen_http_error_detail(exc.response.status_code)) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "模型 API 请求超时。请检查网络后重试。") from exc
    except (httpx.RequestError, AttributeError, KeyError, IndexError, ValueError, TypeError) as exc:
        # Never include provider response bodies, request headers or API key.
        raise HTTPException(502, "调用模型失败：请检查网络、模型名称和 API 地址。") from exc


async def stream_qwen(messages, max_tokens=900, *, json_mode=False, config=None):
    """Stream OpenAI-compatible chat deltas."""
    config = config or llm_settings()
    if not config["api_key"]:
        raise HTTPException(400, "未配置 API Key，请联系模型管理员。")
    headers = {"Authorization": f"Bearer {config['api_key']}"}
    payload, trust_env = model_manager.request_options(config, messages, max_tokens, True, json_mode)
    char_limit = 48000 if json_mode else 10000
    total_chars = 0
    token_usage = {}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(35.0, read=60.0), trust_env=trust_env, follow_redirects=False) as client:
            async with client.stream("POST", config["base_url"] + "/chat/completions", headers=headers, json=payload) as response:
                response.raise_for_status()
                async for raw_line in response.aiter_lines():
                    line = raw_line.strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    chunk = json.loads(data_str)
                    usage = extract_token_usage(chunk.get("usage"))
                    if usage:
                        token_usage = usage
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    if json_mode and choices[0].get("finish_reason") == "length":
                        raise ValueError("Incomplete action")
                    delta = (choices[0].get("delta") or {}).get("content")
                    if isinstance(delta, str) and delta and total_chars < char_limit:
                        piece = delta[:char_limit - total_chars]
                        total_chars += len(piece)
                        yield ("delta", piece)
        if total_chars == 0:
            raise ValueError("Empty model response")
        yield ("usage", token_usage)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, qwen_http_error_detail(exc.response.status_code)) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "模型 API 请求超时。请检查网络后重试。") from exc
    except (httpx.RequestError, AttributeError, KeyError, IndexError, ValueError, TypeError, json.JSONDecodeError) as exc:
        # Never include provider response bodies, request headers or API key.
        raise HTTPException(502, "调用模型失败：请检查网络、模型名称和 API 地址。") from exc


async def stream_demo_agent_reply(prompt):
    answer = demo_agent_reply(prompt)
    chunk_size = 12
    for index in range(0, len(answer), chunk_size):
        yield ("delta", answer[index:index + chunk_size])
        await asyncio.sleep(0.015)
    yield ("usage", {})


async def live_agent_reply(prompt, code, notes, task):
    return await call_qwen(build_agent_messages(prompt, code, notes, task))


async def stream_live_agent_reply(prompt, code, notes, task):
    async for item in stream_qwen(build_agent_messages(prompt, code, notes, task)):
        yield item


@app.post("/api/llm/check")
async def check_llm_connection(request: Request):
    """Small paid live API call to verify key, endpoint and model."""
    require_role(request, "candidate")
    config = llm_settings()
    if not config["api_key"]:
        raise HTTPException(400, "尚未配置 API Key。请联系管理员在模型管理页或 .env 中配置。")
    limit = 256 if config["base_url"] == model_manager.CAMPUS["base_url"] else 24
    _, usage = await call_qwen([{"role": "user", "content": "请只回复：连接成功"}], max_tokens=limit, config=config)
    return {"ok": True, "model": config["model"], "usage": usage}


@app.post("/api/sessions/{sid}/agent")
async def ask_agent(sid: str, data: AgentPrompt, request: Request):
    r, _ = authorize_session(request, sid)
    require_active(r)
    used = sum(1 for item in timeline(sid) if item["type"] == "agent_prompt")
    if used >= r["ai_limit"]:
        raise HTTPException(429, f"AI 使用次数已达到考官设置的上限（{r['ai_limit']} 次）")
    files = json.loads(r["files"])
    task = task_for(r["task_id"], r["task_version"])
    mode = agent_mode()
    # Record prompt before calling provider, including failures, for accountability.
    with db() as conn:
        event(conn, sid, "agent_prompt", {"prompt": data.prompt, "mode": mode})
    if mode == "live":
        answer, usage = await live_agent_reply(data.prompt, files.get(task["entry"]["file"], ""), r["notes"], task)
    else:
        answer, usage = demo_agent_reply(data.prompt), {}
    with db() as conn:
        event(conn, sid, "agent_reply", {"answer": answer, "mode": mode,
                                         "model": llm_settings()["model"] if mode == "live" else None,
                                         "usage": usage})
    return {"answer": answer, "mode": mode,
            "model": llm_settings()["model"] if mode == "live" else None,
            "usage": usage}


@app.post("/api/sessions/{sid}/agent/stream")
async def ask_agent_stream(sid: str, data: AgentPrompt, request: Request):
    r, _ = authorize_session(request, sid)
    require_active(r)
    used = sum(1 for item in timeline(sid) if item["type"] == "agent_prompt")
    if used >= r["ai_limit"]:
        raise HTTPException(429, f"AI 使用次数已达到考官设置的上限（{r['ai_limit']} 次）")
    files = json.loads(r["files"])
    task = task_for(r["task_id"], r["task_version"])
    mode = agent_mode()
    model = llm_settings()["model"] if mode == "live" else None
    code = files.get(task["entry"]["file"], "")
    notes = r["notes"]
    # Record prompt before calling provider, including failures, for accountability.
    with db() as conn:
        event(conn, sid, "agent_prompt", {"prompt": data.prompt, "mode": mode})

    async def event_stream():
        yield sse_event("start", {"mode": mode, "model": model})
        chunks = []
        usage = {}
        source = stream_live_agent_reply(data.prompt, code, notes, task) if mode == "live" else stream_demo_agent_reply(data.prompt)
        try:
            async for kind, value in source:
                if kind == "delta":
                    chunks.append(value)
                    yield sse_event("delta", {"content": value})
                elif kind == "usage":
                    usage = value
            answer = "".join(chunks)
            if not answer.strip():
                raise HTTPException(502, "调用模型失败：请检查网络、模型名称和 API 地址。")
            with db() as conn:
                event(conn, sid, "agent_reply", {"answer": answer, "mode": mode,
                                                 "model": model, "usage": usage})
            yield sse_event("done", {"answer": answer, "mode": mode, "model": model, "usage": usage})
        except HTTPException as exc:
            yield sse_event("error", {"detail": exc.detail, "status": exc.status_code})
        except Exception:
            yield sse_event("error", {"detail": "Agent 流式输出失败，请稍后重试。", "status": 502})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},
    )


def structural_check(code, entry_function, runtime="python"):
    """Syntax-only check; never executes untrusted candidate code."""
    if runtime == "node":
        pattern = rf"\b(?:function|class)\s+{re.escape(entry_function)}\b"
        if not re.search(pattern, code):
            return {"status": "structural", "summary": f"结构校验：找不到 {entry_function} 函数/类。未执行测试。", "passed": None, "total": None, "output": ""}
        return {"status": "structural", "summary": "入口函数检查通过。但 Docker 不可用，未实际运行任何测试。", "passed": None, "total": None, "output": ""}
    if runtime in ("c", "cpp"):
        # Compiling untrusted source on the host would bypass Docker isolation,
        # so the fallback deliberately performs a structure-only check.
        pattern = rf"\b{re.escape(entry_function)}\s*\("
        if not re.search(pattern, code):
            return {"status": "structural", "summary": f"结构校验：找不到 {entry_function} 函数。未执行测试。", "passed": None, "total": None, "output": ""}
        language = "C++" if runtime == "cpp" else "C"
        return {"status": "structural", "summary": f"{language} 入口函数检查通过。但 Docker 不可用，未实际编译或运行测试。", "passed": None, "total": None, "output": ""}
    try:
        tree = ast.parse(code)
    except SyntaxError as ex:
        return {"status": "syntax_error", "summary": f"语法错误：第 {ex.lineno} 行 - {ex.msg}", "passed": None, "total": None, "output": ""}
    funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == entry_function]
    if not funcs:
        return {"status": "structural", "summary": f"结构校验：找不到 {entry_function} 函数/类。未执行测试。", "passed": None, "total": None, "output": ""}
    return {"status": "structural", "summary": "语法与入口函数检查通过。但 Docker 不可用，未实际运行任何测试。", "passed": None, "total": None, "output": ""}


def asset_path(task, path):
    info = task.get("assets", {}).get(path)
    if not info or not re.fullmatch(r"[0-9a-f]{64}",info[0]):
        raise HTTPException(404, "资源不存在")
    src = ROOT / "courseware" / "assets" / info[0]
    if not src.is_file() or src.is_symlink() or src.stat().st_size != info[1]:
        raise HTTPException(404, "未安装对应项目资源")
    return src


@app.get("/api/sessions/{sid}/asset")
def read_project_asset(sid: str, path: str, request: Request):
    row, _ = authorize_session(request, sid, examiner_read=True)
    task = task_for(row["task_id"], row["task_version"])
    return FileResponse(asset_path(task,path),filename=PurePosixPath(path).name,
                        media_type="application/octet-stream")


def materialize_assets(task, root):
    expert_runtime.stage(task, root)
    # Resource placeholders stay small in the database, browser and Git history.
    for name in task.get("assets", {}):
        target = root / name
        if root.resolve() not in target.resolve().parents:
            raise ValueError("资源路径无效")
        try:
            source = asset_path(task,name)
        except HTTPException:
            continue  # Grading uses deterministic fixtures even on lightweight installations.
        target.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(source,target)


def isolated_tests(task, files):
    entry_file = task["entry"]["file"]
    entry_function = task["entry"]["function"]
    code = files.get(entry_file, "")
    runtime = task.get("runtime", "python")
    check = structural_check(code, entry_function, runtime)
    if check["status"] == "syntax_error":
        return check
    if not shutil.which("docker"):
        return check
    with tempfile.TemporaryDirectory(prefix="tracelab-run-") as folder:
        work = Path(folder)
        work.chmod(0o755)  # unprivileged uid needs traversal permission
        if runtime == "python":
            (work / "app").mkdir(parents=True, exist_ok=True)
            (work / "app" / "__init__.py").write_text("", encoding="utf-8")
        # 1) 按 starter 的相对路径写所有初始文件（含公开测试）
        for path, content in task["starter"].items():
            target = work / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        # 2) 用考生当前内容覆盖源码文件，并包含工作区中新建的模块
        for path, content in files.items():
            if is_editable_file_path(task, path):
                target = work / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        materialize_assets(task,work)
        # IMPORTANT: no host subprocess of candidate code. Container requires local Docker daemon.
        default_images = {"python": PYTHON_RUNNER_IMAGE, "node": "node:22-slim",
                          "c": GCC_RUNNER_IMAGE, "cpp": GCC_RUNNER_IMAGE}
        image = task.get("image", default_images.get(runtime, PYTHON_RUNNER_IMAGE))
        visible_command = task.get("test_command", ["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])
        hidden_path = task.get("hidden_test_path", "tests/test_hidden.py")
        if runtime == "node":
            hidden_command = ["node", "--test", hidden_path]
        elif runtime in ("c", "cpp"):
            hidden_command = task["hidden_test_command"]
        else:
            hidden_command = ["python", "-B", "-m", "unittest", "discover", "-s", "tests",
                              "-p", hidden_path.rsplit("/", 1)[-1], "-v"]

        project = expert_runtime.profile(task)
        if project:
            image = expert_runtime.image(task)
            visible_command = expert_runtime.COMMAND
            hidden_command = [*visible_command, "hidden"]

        def run(command):
            """在受限容器内执行一次测试并解析通过/总数；Docker 异常时返回 None。"""
            tmpfs_options = "/tmp:rw,nosuid,exec,size=16m" if runtime in ("c", "cpp") else "/tmp:rw,nosuid,noexec,size=16m"
            name = f"tracelab-check-{uuid.uuid4().hex}"
            limits = expert_runtime.sandbox_limits(project, tmpfs_options)
            cmd = ["docker", "run", "--rm", "--name", name, "--pull=never", "--network=none",
                   "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                   *limits, "--user=65534:65534",
                   "--mount", f"type=bind,src={work},dst=/workspace,readonly",
                   "--workdir", "/workspace", "-e", "PYTHONDONTWRITEBYTECODE=1",
                   image, *command]
            start = time.monotonic()
            deadline = 180 if project else 18
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf8",
                                   errors="replace", timeout=deadline, check=False)
            except subprocess.TimeoutExpired:
                try:
                    subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                return {"status": "timeout", "summary": f"执行超时（{deadline} 秒）",
                        "passed": 0, "total": 0, "output": ""}
            except OSError:
                return None
            output = (p.stdout + "\n" + p.stderr)[-9000:]
            if (p.returncode == 125 and "docker:" in output.lower()) or (
                p.returncode in (126, 127, 255) and output.lstrip().startswith(("exec /", "docker:"))
            ):
                return runner_error(output, hint)
            if project:
                return expert_runtime.result((p.stderr + "\n" + p.stdout)[-9000:], p.returncode, project[-1] if command == hidden_command else 3)
            if runtime == "node":
                total_match = re.search(r"# tests (\d+)", output)
                pass_match = re.search(r"# pass (\d+)", output)
                total = int(total_match.group(1)) if total_match else None
                passed = int(pass_match.group(1)) if pass_match else None
            elif runtime in ("c", "cpp"):
                native_results = re.findall(r"TRACELAB_RESULT\s+(\d+)\s+(\d+)", output)
                passed = sum(int(item[0]) for item in native_results) if native_results else 0
                total = sum(int(item[1]) for item in native_results) if native_results else task.get("test_count_per_suite")
            else:
                matches = re.search(r"Ran (\d+) tests? in", output)
                total = int(matches.group(1)) if matches else None
                fail_match = re.search(r"FAILED \((.*?)\)", output)
                failures = 0
                if fail_match:
                    failures = sum(int(x) for x in re.findall(r"(?:failures|errors)=(\d+)", fail_match.group(1)))
                passed = max(0, total - failures) if total is not None else None
                if p.returncode != 0 and not fail_match and total is not None:
                    passed = 0
            return {"status": "passed" if p.returncode == 0 else "failed",
                    "summary": f"{passed}/{total} 项测试通过 · {time.monotonic()-start:.1f}s",
                    "passed": passed, "total": total, "output": output}

        def runner_error(output, hint):
            return {"status": "runner_error", "summary": f"Docker 启动失败或测试无法执行，{hint}",
                    "passed": None, "total": None, "output": output}

        hint = ("请先运行 ./start.sh 构建评测镜像。" if runtime in ("python", "c", "cpp") else f"请先拉取 {image} 镜像。")

        if project:
            hint = f"请检查专家题镜像 {image} 与运行环境。"
        # 3) 公开测试（隐藏测试此时尚未写入，绝不暴露给考生）
        visible = run(visible_command)
        if visible is None:
            return runner_error('', hint) if project else check
        if visible["status"] == "timeout":
            return visible
        if visible["total"] is None:
            return runner_error(visible["output"], hint)

        # 4) 写入并单独执行隐藏测试，得到独立的公开/隐藏通过率
        if project:
            expert_runtime.stage(task, work, hidden=True)
        else:
            hidden_file = work / hidden_path
            hidden_file.parent.mkdir(parents=True, exist_ok=True)
            hidden_file.write_text(task["hidden_tests"], encoding="utf-8")
        hidden = run(hidden_command)
        if hidden is None or hidden["total"] is None:
            return runner_error("", hint)
        # A timeout must not turn 3/3 public cases into a full pass.
        if hidden["status"] == "timeout" and (project or not task.get("hidden_test_count")):
            return hidden
        if hidden["status"] == "timeout" and task.get("hidden_test_count"):
            hidden["total"] = task["hidden_test_count"]

        vp, vt = visible["passed"] or 0, visible["total"] or 0
        hp, ht = hidden["passed"] or 0, hidden["total"] or 0
        total = vt + ht
        passed = vp + hp
        if total:
            status = "passed" if passed == total and visible["status"] == hidden["status"] == "passed" else "failed"
        else:
            status = "runner_error"
        summary = f"{passed}/{total} 项测试通过 · 公开 {vp}/{vt} · 隐藏 {hp}/{ht}"
        # Tracebacks can include the full input and expected output of a hidden case.
        output = visible["output"][-8800:] + f"\n\n[隐藏测试] {hp}/{ht} · {hidden['status']}"
        return {"status": status, "summary": summary, "passed": passed, "total": total,
                "visible_passed": vp, "visible_total": vt,
                "hidden_passed": hp, "hidden_total": ht, "output": output}


def materialize_terminal_workspace(work, task, files, directories):
    """Expose only the candidate's visible snapshot to a read-only container."""
    work = work.resolve()
    work.chmod(0o755)
    for path, content in files.items():
        if path not in task["starter"] and not is_editable_file_path(task, path):
            continue
        target = (work / path).resolve()
        if work not in target.parents:
            raise HTTPException(422, "工作区文件路径无效")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    materialize_assets(task,work)
    for path in directories:
        if validate_workspace_path(task, path) != path:
            raise HTTPException(422, "工作区文件夹路径无效")
        (work / path).mkdir(parents=True, exist_ok=True)
    if task.get("runtime", "python") == "python":
        package = work / "app"
        package.mkdir(exist_ok=True)
        (package / "__init__.py").touch(exist_ok=True)


def terminal_directory(work, raw_path):
    if "\\" in raw_path or re.search(r"[\x00-\x1f]", raw_path):
        raise HTTPException(422, "终端目录无效")
    if raw_path.startswith("/workspace"):
        suffix = raw_path.removeprefix("/workspace")
        if suffix and not suffix.startswith("/"):
            raise HTTPException(422, "终端目录无效")
        raw_path = suffix.lstrip("/")
    elif raw_path.startswith("/"):
        raise HTTPException(422, "终端目录只能位于工作区内")
    target = (work / raw_path).resolve()
    if target != work and work not in target.parents:
        raise HTTPException(422, "终端目录只能位于工作区内")
    if not target.is_dir():
        raise HTTPException(404, "目录不存在")
    return target.relative_to(work).as_posix() if target != work else ""


def run_terminal_container(work, task, command, cwd):
    runtime = task.get("runtime", "python")
    default_images = {"python": PYTHON_RUNNER_IMAGE, "node": "node:22-slim",
                      "c": GCC_RUNNER_IMAGE, "cpp": GCC_RUNNER_IMAGE}
    image = task.get("image", default_images.get(runtime, PYTHON_RUNNER_IMAGE))
    tmpfs_options = "/tmp:rw,nosuid,exec,size=16m" if runtime in ("c", "cpp") else "/tmp:rw,nosuid,noexec,size=16m"
    project = expert_runtime.profile(task)
    if project:
        image = expert_runtime.image(task)
    name = f"tracelab-term-{uuid.uuid4().hex}"
    docker_cmd = [
        "docker", "run", "--rm", "--name", name, "--pull=never", "--network=none",
        "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        *expert_runtime.sandbox_limits(project, tmpfs_options), "--user=65534:65534",
        "--mount", f"type=bind,src={work},dst=/workspace,readonly",
        "--workdir", f"/workspace/{cwd}" if cwd else "/workspace",
        "-e", "PYTHONDONTWRITEBYTECODE=1", image, "sh", "-lc", command,
    ]
    try:
        process = subprocess.Popen(docker_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
    except OSError as exc:
        raise HTTPException(503, "Docker 评测环境不可用") from exc

    output = bytearray()
    output_limited = threading.Event()

    def read_output():
        while True:
            chunk = process.stdout.read(4096)
            if not chunk:
                break
            remaining = TERMINAL_MAX_OUTPUT_BYTES - len(output)
            output.extend(chunk[:remaining])
            if len(chunk) >= remaining:
                output_limited.set()
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                break

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    timed_out = False
    deadline = 180 if project else TERMINAL_TIMEOUT_SECONDS
    try:
        process.wait(timeout=deadline)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            process.kill()
            process.wait(timeout=2)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
    finally:
        reader.join(timeout=2)
        if timed_out or output_limited.is_set():
            try:
                subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=5, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass

    text = output.decode("utf-8", errors="replace")
    if timed_out:
        return {"cwd": cwd, "exit_code": 124, "status": "timeout", "output": text + f"\n执行超时（{deadline} 秒）"}
    if output_limited.is_set():
        return {"cwd": cwd, "exit_code": 125, "status": "output_limit", "output": text + "\n输出过长，已截断"}
    return {"cwd": cwd, "exit_code": process.returncode, "status": "finished", "output": text}


@app.post("/api/sessions/{sid}/terminal")
def terminal_command(sid: str, data: TerminalCommand, request: Request):
    row, _ = authorize_session(request, sid)
    require_active(row)
    command = data.command.strip()
    if not command or re.search(r"[\x00-\x1f]", command):
        raise HTTPException(422, "请输入单行命令")
    task = task_for(row["task_id"], row["task_version"])
    files = json.loads(row["files"])
    directories = json.loads(row["workspace_dirs"] or "[]")
    with TERMINAL_LOCK:
        if sid in TERMINAL_ACTIVE:
            raise HTTPException(409, "当前已有命令正在执行")
        if not TERMINAL_SLOTS.acquire(blocking=False):
            raise HTTPException(429, "终端繁忙，请稍后重试")
        TERMINAL_ACTIVE.add(sid)
    try:
        with tempfile.TemporaryDirectory(prefix="tracelab-terminal-") as folder:
            work = Path(folder).resolve()
            materialize_terminal_workspace(work, task, files, directories)
            cwd = terminal_directory(work, data.cwd)
            if re.fullmatch(r"cd(?:\s+[^;&|]+)?", command):
                try:
                    parts = shlex.split(command)
                except ValueError as exc:
                    raise HTTPException(422, "目录命令格式无效") from exc
                if len(parts) > 2:
                    raise HTTPException(422, "目录命令格式无效")
                destination = parts[1] if len(parts) == 2 else "/workspace"
                next_path = f"{cwd}/{destination}".lstrip("/") if not destination.startswith("/") else destination
                cwd = terminal_directory(work, next_path)
                result = {"cwd": cwd, "exit_code": 0, "status": "finished", "output": ""}
            else:
                if not shutil.which("docker"):
                    raise HTTPException(503, "Docker 评测环境不可用")
                result = run_terminal_container(work, task, command, cwd)
        with db() as conn:
            event(conn, sid, "terminal_command", {"command": command, "cwd": data.cwd,
                                                   "exit_code": result["exit_code"], "status": result["status"]})
        return result
    finally:
        with TERMINAL_LOCK:
            TERMINAL_ACTIVE.remove(sid)
            TERMINAL_SLOTS.release()


@app.get("/api/sessions/{sid}/test-queue")
async def test_queue_status(sid: str, request: Request):
    authorize_session(request, sid)
    status = TEST_QUEUE.status(sid)
    with db() as conn:
        job = conn.execute("SELECT state FROM test_jobs WHERE session_id=?", (sid,)).fetchone()
    if status["state"] == "idle" and job and job["state"] in ("interrupted", "failed"):
        status["last_state"] = job["state"]
    return status


@app.post("/api/sessions/{sid}/tests")
def run_tests(sid: str, request: Request):
    r, _ = authorize_session(request, sid)
    require_active(r)
    task = task_for(r["task_id"], r["task_version"])
    files = json.loads(r["files"])
    with db() as conn:
        conn.execute("""INSERT INTO test_jobs(session_id,state,created_at) VALUES(?,?,?)
            ON CONFLICT(session_id) DO UPDATE SET state=excluded.state,created_at=excluded.created_at,
            started_at=NULL,finished_at=NULL,error=NULL""", (sid, "queued", now()))
    queue_wait = TEST_QUEUE.acquire(sid)
    try:
        with db() as conn:
            conn.execute("UPDATE test_jobs SET state='running',started_at=? WHERE session_id=?", (now(), sid))
        result = isolated_tests(task, files)
        with db() as conn:
            conn.execute("UPDATE test_jobs SET state='finished',finished_at=? WHERE session_id=?", (now(), sid))
    except Exception as exc:
        with db() as conn:
            conn.execute("UPDATE test_jobs SET state='failed',finished_at=?,error=? WHERE session_id=?",
                         (now(), type(exc).__name__, sid))
        raise
    finally:
        TEST_QUEUE.release(sid)
    result["at"] = now()
    result["queue_wait_seconds"] = round(queue_wait, 2)
    with db() as conn:
        conn.execute("UPDATE sessions SET last_result=? WHERE id=?", (json.dumps(result, ensure_ascii=False), sid))
        event(conn, sid, "tests_ran", {"status": result["status"], "passed": result["passed"],
                                       "total": result["total"], "summary": result["summary"],
                                       "queue_wait_seconds": result["queue_wait_seconds"]})
    return result


def sign_payload(obj):
    """规范化序列化 + HMAC 签名，用于人工评分等需防篡改的记录。"""
    signed = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return signed, hmac.new(APP_SECRET, signed.encode(), hashlib.sha256).hexdigest()


def score_session(events, result, notes, task, benchmark=None):
    """按 评分细则设计说明.md 的细则对一场考试做自动初评。

    评分维度（满分 100）：
    - result/result_visible/result_hidden：正确性 50（公开测试 20 + 隐藏测试 30）
    - process：过程方法 20（分析→复现→修改→验证→收敛，锚定事件时序）
    - agent：AI 协作 15（仅真实模型，考察"调用→验证→收敛"闭环）
    - quality：工程质量 15，由考官人工复核（本函数恒为 None，见 /grade）
    """
    runs = [e for e in events if e["type"] == "tests_ran"]
    edits = [e for e in events if e["type"] == "code_edited"]
    prompts = [e for e in events if e["type"] == "agent_prompt" and e["detail"].get("mode") == "live"]
    replies = [e for e in events if e["type"] == "agent_reply" and e["detail"].get("mode") == "live"]
    ai_eligible = agent_mode() == "live" or bool(prompts or replies)
    if task.get("role") == "AI 产品经理":
        has_real_test = bool(result and result.get("total") and not (edits and runs and edits[-1]["id"] > runs[-1]["id"]))
        result_max, process_each, agent_use, agent_verify, quality_max = 30, 5, 2, 3, 50
        process_max = 3 * process_each
        agent_max = agent_use + agent_verify
        result_score = round(result_max * result["passed"] / result["total"], 1) if has_real_test else None
        # Observable evidence heuristics; not an assessment of cognitive ability.
        details = {
            "problem_analysis": process_each if len(notes.strip()) >= 30 else 0,
            "reproduction": process_each if runs and edits and runs[0]["id"] < edits[0]["id"] and runs[0]["detail"].get("total") else 0,
            "iterative_validation": process_each if (edits and any(e["id"] > edits[0]["id"] and e["detail"].get("total") for e in runs)) else 0,
            "ai_use": agent_use if prompts and replies else 0,
            "ai_verification": agent_verify if replies and any(e["id"] > replies[-1]["id"] and e["detail"].get("total") for e in runs) else 0,
        }
        process_score = details["problem_analysis"] + details["reproduction"] + details["iterative_validation"]
        agent_score = details["ai_use"] + details["ai_verification"] if ai_eligible else None
        evaluated_max = process_max + (result_max if result_score is not None else 0) + (agent_max if agent_score is not None else 0)
        return {"checklist": task.get("checklist", []), "result": result_score, "process": process_score, "agent": agent_score,
                "quality": None, "auto_subtotal": round((result_score or 0) + process_score + (agent_score or 0), 1),
                "max_auto": evaluated_max, "framework_auto_max": result_max + process_max + agent_max,
                "category_max": {"result": result_max, "process": process_max,
                                 "agent": agent_max, "quality": quality_max},
                "quality_label": "产品判断与方案质量",
                "details": details,
                "remark": "代码与过程自动分最多 50 分。产品判断人工评审 50 分：问题定义与业务目标 15 分、风险与取舍 15 分、证据与验证计划 10 分、方案可执行性与表达 10 分。考官须阅读全部工作区文件和分析笔记；自动分不得替代正式招聘判断。"}

    def ratio(e):
        d = e["detail"]
        return d.get("passed", 0) / d["total"] if d.get("total") else None

    # ① 正确性：区分公开（验收基线）与隐藏（泛化/鲁棒性）测试。
    visible_score = hidden_score = result_score = None
    correctness_max = 0
    stale = bool(edits and runs and edits[-1]["id"] > runs[-1]["id"])
    if stale:
        # 最终代码在最后一次测试之后又被修改且未重新测试，不能据此判分。
        result_note = "最终代码未运行测试，正确性待测"
    elif result and result.get("total"):
        vt, ht = result.get("visible_total"), result.get("hidden_total")
        if vt and ht:
            visible_score = round(20 * result.get("visible_passed", 0) / vt, 1)
            hidden_score = round(30 * result.get("hidden_passed", 0) / ht, 1)
            result_score = round(visible_score + hidden_score, 1)
            correctness_max = 50
            result_note = f"公开 {visible_score}/20 · 隐藏 {hidden_score}/30"
        elif vt:
            visible_score = round(20 * result.get("visible_passed", 0) / vt, 1)
            result_score = visible_score
            correctness_max = 20
            result_note = "仅公开测试可执行，隐藏测试待测"
        else:
            result_score = round(50 * result.get("passed", 0) / result["total"], 1)
            correctness_max = 50
            result_note = "无公开/隐藏拆分，按合计 50 分计"
    elif result and result.get("status") in ("syntax_error", "timeout"):
        result_score = 0
        correctness_max = 50
        result_note = "代码语法错误/执行超时，正确性记 0 分"
    else:
        result_note = "Docker 不可用或未执行测试，正确性待测"

    # ② 过程方法：锚定不可伪造的事件时序。
    first_run = next((e for e in runs if ratio(e) is not None), None)
    analysis = 5 if notes and len(notes.strip()) >= 12 else 0
    reproduction = 5 if (first_run and edits and first_run["id"] < edits[0]["id"]) else 0
    validation = 5 if (edits and any(e["id"] > edits[0]["id"] and ratio(e) is not None for e in runs)) else 0
    valid_runs = [e for e in runs if ratio(e) is not None]
    convergence = 5 if len(valid_runs) >= 2 and ratio(valid_runs[-1]) >= ratio(valid_runs[0]) else 0
    process_score = analysis + reproduction + validation + convergence

    # ③ AI 协作：仅真实模型，衡量"是否真的帮上忙"而非"是否用过"。
    agent_score = None
    ai_details = {}
    if ai_eligible:
        ai_use = 5 if (prompts and replies) else 0
        ai_verification = 5 if (replies and any(e["id"] > replies[-1]["id"] and ratio(e) is not None for e in runs)) else 0
        before = [e for e in valid_runs if replies and e["id"] < replies[-1]["id"]]
        after = [e for e in valid_runs if replies and e["id"] > replies[-1]["id"]]
        ai_convergence = 5 if (before and after and ratio(after[-1]) >= ratio(before[-1])) else 0
        agent_score = ai_use + ai_verification + ai_convergence
        ai_details = {"ai_use": ai_use, "ai_verification": ai_verification, "ai_convergence": ai_convergence}

    details = {
        "analysis": analysis, "reproduction": reproduction,
        "validation": validation, "convergence": convergence,
        **ai_details,
    }
    evidence = {}
    if (task.get("training_target") or {}).get("metric") == "benchmark_score":
        metrics = json.loads(benchmark["evaluation"] or "{}") if benchmark else {}
        value = metrics.get("benchmark_score")
        verified = isinstance(value, (int, float)) and 0 <= value <= 100
        tests = round(20 * result_score / correctness_max, 1) if correctness_max == 50 else 0
        performance = round(0.3 * value, 1) if verified else 0
        visible_score = hidden_score = None
        result_score, correctness_max = round(tests + performance, 1), 50
        result_note = f"代码测试 {tests}/20 · 独立评估 {performance}/30"
        if not verified:
            result_note += "（提交版本无有效评估）"
        evidence = {"benchmark": {"job_id": benchmark["id"] if benchmark else None,
                                  "metrics": metrics, "points": performance, "tests": tests}}
    auto_subtotal = round((result_score or 0) + process_score + (agent_score or 0), 1)
    evaluated_max = correctness_max + 20 + (15 if agent_score is not None else 0)
    return {
        "result": result_score, "result_visible": visible_score, "result_hidden": hidden_score,
        "result_note": result_note, **evidence,
        "process": process_score, "agent": agent_score,
        "quality": None, "quality_comment": None,
        "auto_subtotal": auto_subtotal, "max_auto": evaluated_max, "framework_auto_max": 85,
        "checklist": task.get("checklist", []),
        "details": details,
        "remark": (result_note + "。仅采用提交版本最后一次成功的独立评估。过程20分、AI协作15分、工程质量15分。") if evidence else (
            "正确性：公开测试 20 分（验收基线）+ 隐藏测试 30 分（泛化与鲁棒性），由 Docker 隔离执行。"
            "过程 20 分锚定事件时序（分析→复现→修改→验证→收敛），非字数开关。"
            "AI 协作 15 分仅计真实模型调用，并要求建议后验证、结果收敛。"
            "工程质量 15 分请考官在评分界面按题目踩分点人工复核；自动初评不应用于正式招聘决策。"
        ),
    }


@app.post("/api/sessions/{sid}/submit")
def submit(sid: str, request: Request):
    r, _ = authorize_session(request, sid, allow_result=True)
    if r["status"] != "submitted":
        finalize_submission(sid)
    return session_view(sid, candidate=True)


class ManualGrade(BaseModel):
    quality: int = Field(ge=0, le=50)
    comment: str = Field(default="", max_length=2000)


@app.post("/api/sessions/{sid}/grade")
def grade_session(sid: str, data: ManualGrade, request: Request):
    """按交卷时的评分规则复核工程质量或产品判断。"""
    examiner = require_permission(request, "grade_exams")
    r = row_or_404(sid)
    if r["is_mock"]:
        raise HTTPException(403, "模拟考试不参与正式考务和评分")
    if r["status"] != "submitted":
        raise HTTPException(409, "考试尚未提交，无法评分")
    maximum = json.loads(r["submission"])["score"].get("category_max", {}).get("quality", 15)
    if data.quality > maximum:
        raise HTTPException(422, f"人工评分不得超过 {maximum} 分")
    grade = {"quality": data.quality, "comment": data.comment.strip(),
             "at": now(), "examiner_id": examiner["id"], "examiner_name": examiner["display_name"]}
    _, signature = sign_payload(grade)
    grade["integrity_signature"] = signature
    with db() as conn:
        conn.execute("UPDATE sessions SET manual_grade=? WHERE id=?",
                     (json.dumps(grade, ensure_ascii=False), sid))
    return session_view(sid)


DEADLINE_SWEEPER_STARTED = False
DEADLINE_SWEEPER_LOCK = threading.Lock()


def deadline_sweeper():
    """Server-side safety net: submit expired sessions even when the browser disconnects."""
    while True:
        try:
            with db() as conn:
                rows = conn.execute("SELECT * FROM sessions WHERE status='active'").fetchall()
            for row in rows:
                if remaining_seconds(row) <= 0:
                    finalize_submission(row["id"], automatic=True, reason="time_expired")
        except Exception:
            # A transient locked database must not stop future deadline checks.
            pass
        time.sleep(2)


@app.on_event("startup")
def start_deadline_sweeper():
    global DEADLINE_SWEEPER_STARTED
    with DEADLINE_SWEEPER_LOCK:
        if not DEADLINE_SWEEPER_STARTED:
            threading.Thread(target=deadline_sweeper, name="deadline-sweeper", daemon=True).start()
            DEADLINE_SWEEPER_STARTED = True

class QwenModelController:
    """用当前启用的模型驱动 harness：每步根据用户指令、题目、工作区与历史返回一个结构化动作。"""
    ACTION_SCHEMA = (
        "可用动作（每步只输出一个合法 JSON 对象，不要输出 JSON 以外的文字）：\n"
        '{"action":"list_files","arguments":{}}\n'
        '{"action":"search_files","arguments":{"query":"路径或源码关键词","offset":0}}\n'
        '{"action":"read_file","arguments":{"path":"相对路径","offset":0,"max_chars":4000}}\n'
        '{"action":"edit_file","arguments":{"path":"相对路径","old_text":"精确匹配的旧代码片段","new_text":"替换后的新代码片段"}}\n'
        '{"action":"write_file","arguments":{"path":"相对路径","content":"完整文件内容"}}\n'
        '{"action":"run_command","arguments":{"command":["命令","参数",...]}}\n'
        '{"action":"run_tests","arguments":{}}\n'
        '{"action":"finish_task","arguments":{"summary":"给用户的最终回复或修改总结"}}\n'
    )

    def __init__(self, readme="", instruction="", chat_history=None, editable_files=None,
                 *, intent="auto", on_delta=None):
        self.intent = intent
        self.on_delta = on_delta
        self.saved_edit = False
        self.stop_event = None
        self.readme = readme or ""
        self.instruction = (instruction or "").strip()
        self.chat_history = list(chat_history or [])
        self.editable_files = list(editable_files or [])
        self.token_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    def next_action(self, context, history):
        if agent_mode() != "live":
            raise RuntimeError("未配置 LLM_API_KEY，无法用真实模型驱动 harness")
        system = (
            "你是嵌入在 IDE 中的自主编程 Agent（类似 Claude Code / Codex）。"
            "你可以直接调用工具查看项目文件、修改源码文件并运行测试，从而完成用户的编程指令。\n"
            "工作原则：\n"
            "1) 如果用户要求修复 bug、实现功能、重构或修改文件：先用 read_file 阅读相关源码和测试文件；"
            "修改已有文件优先使用 edit_file（只需传入要替换的局部 old_text 与 new_text，更准确且不易出错），新建文件或整体重写时使用 write_file；"
            "随后用 run_tests 验证，若测试失败则继续定位并修复，直到通过后再调用 finish_task 简洁总结修改内容与测试结果。\n"
            "2) 如果用户只是提问、要求解释代码或咨询思路而未要求改代码：按需 read_file 后直接调用 finish_task 回答，不要擅自修改文件。\n"
            "3) 只允许修改可编辑的源码文件（或在其源码目录下新建文件），禁止修改只读测试文件或 README。\n"
            "4) 每步严格只输出一个合法 JSON 对象，字符串中的换行和引号必须正确转义。"
            "\n\n" + self.ACTION_SCHEMA
        )
        if self.intent == "edit":
            system += "\n用户已选择直接改码。必须实际调用编辑工具并成功保存，禁止仅提供代码示例或声称已改。"
        elif self.intent == "analyze":
            system += "\n用户选择仅分析。只允许 list_files、search_files、read_file、finish_task，禁止修改或执行命令。"
        files = context.get("files") or []
        # Keep exact task paths visible even when the repository listing is truncated.
        priority = [path for path in files if path in self.readme or path.startswith("tests/")]
        priority.extend(path for path in self.editable_files[:2] if path in files)
        files = list(dict.fromkeys(priority + list(files)))
        if "docs/scope.md" in files and "tests/runner.json" in files:
            system += ("\n本题为离线专家工程。先读取 docs/scope.md 和 tests/test_public.py，"
                       "用 search_files 查询 docs/upstream.md 中所需接口，勿猜测路径。"
                       "不可通过 run_command 写入只读工作区。使用 edit_file 或 write_file 逐模块改动，"
                       "每完成一部分运行 run_tests 获取真实结果。不要改测试或规避验收。")
        if "repo/replay.h" in files and "EXAM_REPLAY" in self.readme and self.editable_files:
            system += ("\n本题 repo/replay.h 仅声明接口，与 tests/ 下文件均只读，绝不能写入。"
                       "实现位置为以下两个可编辑 .cpp 文件开头的 #ifdef EXAM_REPLAY 分支：\n"
                       + "\n".join(self.editable_files[:2]) +
                       "\n分别读取这两个文件开头后，用 edit_file 一次替换一个完整的占位函数，保留 #else 后原代码。"
                       "先查看 repo/replay.h。Rows 为 vector<vector<int>>，列表初始化须避免 long long 或 size_t 到 int 的窄化。标准库 include 放在分支内，不改头文件。成功保存后不要重复替换。")
        parts = [f"题目：{context.get('task', '')}"]
        parts.append("所有路径相对工作区根目录，直接使用以下真实路径，不添加项目目录前缀：\n" + "\n".join(priority[:20]))
        if self.instruction:
            parts.append(f"用户最新指令：\n{self.instruction}")
        if self.editable_files:
            parts.append("部分可编辑文件：" + ", ".join(self.editable_files[:24]))
            parts.append("大型仓库列表可能截断。用 search_files 跨目录检索接口、调用点与测试。用命中 offset 从 read_file 定位，分段追踪后再局部编辑。")
        if self.chat_history:
            chat_lines = []
            for item in self.chat_history[-6:]:
                role = "用户" if item.get("role") == "user" else "助手"
                chat_lines.append(f"{role}：{str(item.get('content', ''))[:600]}")
            parts.append("最近对话：\n" + "\n".join(chat_lines))
        parts.append(f"题目说明(README)：\n{self.readme[:2500]}")
        parts.append("当前工作区文件：\n" + ("\n".join(str(f) for f in files[:100]) or "(空)"))
        parts.append(f"本轮执行历史：\n{self._recent_history(history)}")
        excerpts = {}
        repeats = 0
        for event in history:
            if event.type == "model_action" and event.detail.get("action") in ("edit_file", "write_file", "run_command", "run_tests"):
                excerpts.clear()
                repeats = 0
            if event.type != "tool_finished":
                continue
            result = event.detail.get("result") or {}
            if result.get("cached"):
                repeats += 1
            if event.detail.get("tool") == "read_file":
                path = result.get("path")
                if result.get("offset", 0) == 0:
                    excerpts[path] = str(result.get("content", ""))[:650]
        if repeats:
            parts.append("已读取的文件开头（仅供参考，不要重复读取同一段）：\n" +
                         "\n".join(f"{path}\n{snippet}" for path, snippet in list(excerpts.items())[:8]))
            if self.intent == "edit":
                system += "\n已重复查阅相同内容。请直接 edit_file 完成首个可确定的局部修改，保留其他代码；缺少信息时仅查询新的位置。"
            else:
                system += "\n已重复查阅相同内容。按用户意图给出回答或推进修改，不要重复搜索或读取同一段。"
        parts.append(f"剩余 {context.get('remaining', '未知')} 步（含本步）。已有足够信息时立即按用户要求编辑或回答，预留验证和总结步骤。")
        parts.append("请输出下一步要执行的一个动作（只输出 JSON 对象）。")
        user = "\n\n".join(parts)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        answer, usage = asyncio.run(self._stream_action(messages))
        if isinstance(usage, dict):
            for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
                if isinstance(usage.get(k), int):
                    self.token_usage[k] += usage[k]
        action = self._parse_action(answer)
        if not isinstance(action.get("action"), str):
            raise ValueError("模型未返回有效的工具名称")
        if self.intent == "analyze" and action["action"] not in ("list_files", "read_file", "search_files", "finish_task"):
            raise ValueError("仅分析模式不能写文件或执行命令")
        if self.intent == "edit" and action["action"] == "finish_task" and not self.saved_edit:
            raise ValueError("尚未保存任何修改，请先读取目标文件并调用 edit_file 或 write_file")
        args = action.get("arguments")
        if action["action"] == "read_file" and isinstance(args, dict):
            path = args.get("path")
            if (isinstance(path, str) and path and path not in files and not path.startswith("/")
                    and not {"..", ".git"}.intersection(path.split("/"))):
                matches = [f for f in files if Path(f).name == Path(path).name]
                if len(matches) == 1:
                    args["path"] = matches[0]
                elif matches:
                    raise ValueError(f"路径 {path} 不存在，请从同名文件选择：{matches[:6]}")
        return action

    def bind_stop_event(self, stop_event):
        self.stop_event = stop_event

    async def _stream_action(self, messages):
        request = asyncio.create_task(self._consume_action(messages))
        try:
            while not request.done():
                if self.stop_event and self.stop_event.is_set():
                    raise InterruptedError("run aborted")
                await asyncio.wait({request}, timeout=0.1)
            return request.result()
        finally:
            if not request.done():
                request.cancel()
                await asyncio.gather(request, return_exceptions=True)

    async def _consume_action(self, messages):
        # Show only the decoded user-facing field. Execute only a complete action.
        text, usage, sent = "", {}, 0
        field = None
        async for kind, piece in stream_qwen(messages, max_tokens=8192, json_mode=True):
            if kind == "usage":
                usage = piece
                continue
            text += piece
            if not self.on_delta:
                continue
            if field is None:
                match = re.search(r'"action"\s*:\s*"(finish_task|write_file|edit_file)"', text)
                if not match:
                    continue
                name = match.group(1)
                if self.intent == "analyze" and name != "finish_task":
                    continue
                if name == "finish_task" and self.intent == "edit" and not self.saved_edit:
                    continue
                key = {"finish_task": "summary", "write_file": "content", "edit_file": "new_text"}[name]
                field = re.search(r'(?<!\\)"' + key + r'"\s*:\s*"', text)
                if not field:
                    continue
            raw = text[field.end():]
            try:
                value, _ = json.JSONDecoder().raw_decode('"' + raw + '"')
            except ValueError:
                # A chunk may end inside an escape sequence or Unicode codepoint.
                continue
            if value and 0xD800 <= ord(value[-1]) <= 0xDBFF:
                value = value[:-1]
            if len(value) > sent:
                self.on_delta("delta" if name == "finish_task" else "code_delta", value[sent:])
                sent = len(value)
        return text, usage

    @staticmethod
    def _summarize(value, limit=400):
        if isinstance(value, str):
            return value[:limit]
        try:
            return json.dumps(value, ensure_ascii=False)[:limit]
        except (TypeError, ValueError):
            return str(value)[:limit]

    @staticmethod
    def _format_tool_result(tool, result):
        if not isinstance(result, dict):
            return QwenModelController._summarize(result, 1000)
        if tool == "search_files":
            return json.dumps(result,ensure_ascii=False)
        if tool == "read_file":
            content = str(result.get("content", ""))
            suffix = f"\n...(已截断) next_offset={result.get('offset',0)+min(4000,len(content))}" if len(content) > 4000 or result.get("truncated") else ""
            return f"path={result.get('path')}\n```text\n{content[:4000]}{suffix}\n```"
        if tool in ("write_file", "edit_file"):
            diff = str(result.get("diff", ""))
            return f"path={result.get('path')} changed={result.get('changed')}\ndiff:\n{diff[:1500]}"
        if tool in ("run_tests", "run_command"):
            stdout = str(result.get("stdout", ""))[-1800:]
            stderr = str(result.get("stderr", ""))[-1800:]
            return (
                f"exit_code={result.get('exit_code')} timed_out={result.get('timed_out')} "
                f"sandbox={result.get('sandbox')}\nstdout:\n{stdout}\nstderr:\n{stderr}"
            )
        if tool == "list_files":
            return QwenModelController._summarize(result.get("files", []), 1000)
        return QwenModelController._summarize(result, 1000)

    @staticmethod
    def _recent_history(history, limit=14):
        lines = []
        relevant = [
            e for e in history
            if e.type in ("model_action", "tool_finished", "tool_error", "model_error")
        ]
        for e in relevant[-limit:]:
            d = e.detail or {}
            if e.type == "tool_finished":
                tool = d.get("tool", "?")
                lines.append(f"[步骤{d.get('step', '?')} 工具结果 {tool}]\n{QwenModelController._format_tool_result(tool, d.get('result'))}")
            elif e.type == "tool_error":
                lines.append(f"[步骤{d.get('step', '?')} 工具错误 {d.get('tool', '?')}] {QwenModelController._summarize(d.get('error'), 600)}")
            elif e.type == "model_error":
                label = "动作被拒绝，请按提示调整" if str(d.get("error")).startswith("路径 ") else "动作格式错误，请严格输出合法 JSON"
                lines.append(f"[步骤{d.get('step', '?')} {label}] {QwenModelController._summarize(d.get('error'), 600)}")
            elif e.type == "model_action":
                act = d.get("action", "?")
                args = d.get("arguments") or {}
                if act == "write_file":
                    lines.append(f"[步骤{d.get('step', '?')} 动作 write_file] path={args.get('path')} ({len(str(args.get('content', '')))} chars)")
                elif act == "edit_file":
                    lines.append(f"[步骤{d.get('step', '?')} 动作 edit_file] path={args.get('path')}")
                else:
                    lines.append(f"[步骤{d.get('step', '?')} 动作 {act}] {QwenModelController._summarize(args, 400)}")
        return "\n".join(lines) or "(无)"

    @staticmethod
    def _parse_action(text):
        text = (text or "").strip()
        if not text:
            raise ValueError("模型未返回 JSON 动作：(空)")
        decoder = json.JSONDecoder()
        first_dict = None
        idx = 0
        while True:
            pos = text.find("{", idx)
            if pos == -1:
                break
            try:
                obj, end = decoder.raw_decode(text, pos)
                if isinstance(obj, dict):
                    if isinstance(obj.get("action"), str):
                        return obj
                    if first_dict is None:
                        first_dict = obj
                idx = max(pos + 1, end)
            except json.JSONDecodeError:
                idx = pos + 1
        if first_dict is not None:
            return first_dict
        start = text.find("{")
        if start == -1:
            raise ValueError(f"模型未返回 JSON 动作：{text[:500]}")
        raise ValueError(f"模型动作 JSON 解析失败：{text[start:start + 500]}")


class HarnessStart(BaseModel):
    session_id: str = Field(min_length=36, max_length=36)
    task: str = Field(default="", max_length=4000)
    actions: list[dict] = Field(default_factory=list, max_length=50)
    max_steps: int = Field(default=20, ge=1, le=100)
    mode: str = Field(default="scripted", pattern="^(scripted|live)$")


def _harness_view(r):
    snap = r.snapshot()
    usage = getattr(r.controller, "token_usage", None)
    if usage:
        snap["token_usage"] = dict(usage)
    return snap


def _harness_get(run_id, request):
    r = HARNESS_RUNS.get(run_id)
    if not r:
        raise HTTPException(404, "coding harness 运行不存在")
    authorize_session(request, r.session_id, examiner_read=True)
    return r


def _harness_runtime_config(task):
    if expert_runtime.profile(task):
        return expert_runtime.image(task), expert_runtime.COMMAND.copy()
    runtime = task.get("runtime", "python")
    default_images = {"python": PYTHON_RUNNER_IMAGE, "node": "node:22-slim",
                      "c": GCC_RUNNER_IMAGE, "cpp": GCC_RUNNER_IMAGE}
    image = task.get("image", default_images.get(runtime, PYTHON_RUNNER_IMAGE))
    test_command = task.get("test_command", ["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])
    return image, test_command


def _cleanup_harness_runs(grace_seconds=300):
    now_ = time.time()
    with HARNESS_RUNS_LOCK:
        stale = [rid for rid, r in HARNESS_RUNS.items()
                 if getattr(r, "finished_at", None) and now_ - r.finished_at > grace_seconds]
        for rid in stale:
            HARNESS_RUNS.pop(rid, None)


def _harness_temp_dir():
    """Put temporary harness workspaces outside the project tree so uvicorn --reload never restarts on edits."""
    root = Path(tempfile.gettempdir()) / "tracelab_harness_runs" / str(uuid.uuid4())
    root.mkdir(parents=True, exist_ok=True)
    return root


def _validate_agent_write_path(task, raw_path):
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("path is required")
    normalized = raw_path.strip().replace("\\", "/")
    if normalized in task["starter"] and normalized not in task["editable"]:
        raise ValueError(f"文件 {normalized} 为只读文件，不可修改")
    try:
        return validate_workspace_path(task, normalized)
    except HTTPException as exc:
        raise ValueError(str(exc.detail)) from exc


def _apply_session_file_write(sid, task, path, content, *, expected_revision, source="agent"):
    """Persist an agent file edit directly to the active session DB, audit log and Git repo."""
    r = enforce_deadline(sid)
    if r["status"] != "active":
        raise ValueError("考试会话未处于进行中状态，无法修改文件")
    directories = json.loads(r["workspace_dirs"] or "[]")
    if path in directories:
        raise ValueError(f"路径 {path} 已被文件夹占用")
    files = json.loads(r["files"])
    path_parts = PurePosixPath(path).parts
    if any(PurePosixPath(*path_parts[:depth]).as_posix() in files for depth in range(1, len(path_parts))):
        raise ValueError(f"路径 {path} 的上级目录已被文件占用")
    created = path not in files
    old = files.get(path, "")
    changed = created or old != content
    diff_lines = list(difflib.unified_diff(old.splitlines(), content.splitlines(), lineterm=""))
    added = sum(1 for x in diff_lines if x.startswith("+") and not x.startswith("+++"))
    removed = sum(1 for x in diff_lines if x.startswith("-") and not x.startswith("---"))
    if changed:
        files[path] = content
        directories = list(dict.fromkeys(directories + workspace_directories(task, path)))
        with db() as conn:
            written = conn.execute(
                "UPDATE sessions SET files=?,workspace_dirs=?,revision=revision+1 "
                "WHERE id=? AND revision=? AND status='active'",
                (json.dumps(files, ensure_ascii=False), json.dumps(directories, ensure_ascii=False),
                 sid, expected_revision),
            )
            if written.rowcount != 1:
                raise ValueError("工作区已变更，已阻止覆盖，请刷新后重试")
            event(conn, sid, "code_edited", {
                "path": path,
                "added": added,
                "removed": removed,
                "created": created,
                "source": source,
                "diff": "\n".join(diff_lines)[:6000],
            })
        commit_session_file(sid, path, content)
    return {
        "path": path,
        "content": content,
        "revision": expected_revision + int(changed),
        "directories": directories,
        "created": created,
        "changed": changed,
        "added": added,
        "removed": removed,
    }


def _compact_harness_steps(events):
    steps = []
    for e in events:
        d = e.detail or {}
        if e.type == "model_action":
            act = d.get("action", "")
            args = d.get("arguments") or {}
            summary = args.get("path", "") if act in ("read_file", "write_file", "edit_file") else (
                " ".join(args.get("command") or []) if act == "run_command" else ""
            )
            if act == "search_files":
                summary = str(args.get("query", ""))[:200]
            steps.append({"type": "action", "step": d.get("step"), "action": act, "target": summary})
        elif e.type == "tool_finished":
            tool = d.get("tool", "")
            r = d.get("result") or {}
            info = {}
            if tool in ("write_file", "edit_file"):
                info = {"path": r.get("path"), "changed": r.get("changed"), "added": r.get("added", 0), "removed": r.get("removed", 0)}
            elif tool == "read_file":
                info = {"path": r.get("path"), "chars": len(str(r.get("content", "")))}
            elif tool == "search_files":
                info = {"count": len(r.get("hits") or [])}
            elif tool == "list_files":
                info = {"count": len(r.get("files") or [])}
            elif tool in ("run_tests", "run_command"):
                info = {"exit_code": r.get("exit_code"), "sandbox": r.get("sandbox"), "timed_out": r.get("timed_out")}
            steps.append({"type": "tool_result", "step": d.get("step"), "tool": tool, "info": info})
        elif e.type in ("tool_error", "model_error"):
            steps.append({"type": e.type, "step": d.get("step"), "error": str(d.get("error", ""))[:300]})
    return steps


class AgentLoopRequest(BaseModel):
    intent: Literal["auto", "edit", "analyze"] = "auto"
    prompt: str = Field(min_length=1, max_length=4000)
    max_steps: int = Field(default=12, ge=1, le=100)


@app.post("/api/sessions/{sid}/agent/loop")
async def run_agent_loop(sid: str, data: AgentLoopRequest, request: Request):
    r, _ = authorize_session(request, sid)
    r = require_active(r)
    history_events = timeline(sid)
    used = sum(1 for item in history_events if item["type"] == "agent_prompt")
    if used >= r["ai_limit"]:
        raise HTTPException(429, f"AI 使用次数已达到考官设置的上限（{r['ai_limit']} 次）")
    task_obj = task_for(r["task_id"], r["task_version"])
    mode = agent_mode()
    if data.intent == "edit" and mode != "live":
        raise HTTPException(409, "直接改码需要配置模型 API Key")
    model = llm_settings()["model"] if mode == "live" else None
    with db() as conn:
        event(conn, sid, "agent_prompt", {"prompt": data.prompt, "mode": mode, "intent": data.intent})

    if mode != "live":
        async def demo_stream():
            yield sse_event("start", {"mode": "demo", "model": None, "run_id": None})
            chunks = []
            async for kind, value in stream_demo_agent_reply(data.prompt):
                if kind == "delta":
                    chunks.append(value)
                    yield sse_event("delta", {"content": value})
            answer = "".join(chunks)
            with db() as conn:
                event(conn, sid, "agent_reply", {"answer": answer, "mode": "demo", "model": None, "usage": {}})
            yield sse_event("done", {"answer": answer, "mode": "demo", "model": None, "usage": {}, "changed_files": [], "steps": [], "status": "completed"})

        return StreamingResponse(demo_stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    recent_chat = []
    for item in history_events:
        if item["type"] == "agent_prompt":
            recent_chat.append({"role": "user", "content": (item.get("detail") or {}).get("prompt", "")})
        elif item["type"] == "agent_reply":
            recent_chat.append({"role": "assistant", "content": (item.get("detail") or {}).get("answer", "")})

    files = json.loads(r["files"])
    run_root = _harness_temp_dir()
    for rel_path, content in files.items():
        target = run_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    materialize_assets(task_obj,run_root)
    image, test_command = _harness_runtime_config(task_obj)
    event_q: queue.Queue = queue.Queue()
    controller = QwenModelController(
        intent=data.intent,
        on_delta=lambda kind, content: event_q.put((kind, {"content": content})),
        readme=files.get("README.md") or task_obj["starter"].get("README.md", ""),
        instruction=data.prompt,
        chat_history=recent_chat,
        editable_files=task_obj["editable"],
    )
    expected_revision = r["revision"]

    def on_file_written(path: str, content: str, _diff: str) -> None:
        nonlocal expected_revision
        update = _apply_session_file_write(sid, task_obj, path, content, expected_revision=expected_revision)
        expected_revision = update["revision"]
        controller.saved_edit = True
        event_q.put(("file_updated", update))

    def on_event(ev: HarnessEvent) -> None:
        if ev.type == "tool_finished" and (ev.detail or {}).get("tool") == "read_file":
            # Avoid sending megabytes of file content over SSE; keep metadata only.
            res = (ev.detail or {}).get("result") or {}
            detail = {
                "step": ev.detail.get("step"),
                "tool": "read_file",
                "result": {"path": res.get("path"), "chars": len(str(res.get("content", ""))), "truncated": bool(res.get("truncated"))},
            }
        elif ev.type == "model_action" and (ev.detail or {}).get("action") in ("write_file", "edit_file"):
            args = (ev.detail or {}).get("arguments") or {}
            detail = {"step": ev.detail.get("step"), "action": ev.detail.get("action"), "arguments": {"path": args.get("path", "")}}
        else:
            detail = ev.detail
        event_q.put(("agent_event", {
            "sequence": ev.sequence,
            "type": ev.type,
            "detail": detail,
            "step": runner.current_step,
            "max_steps": runner.max_steps,
            "token_usage": dict(controller.token_usage),
        }))

    _cleanup_harness_runs()
    runner = HarnessRunner(
        run_root,
        controller,
        task=task_obj.get("title", ""),
        mode="live",
        max_steps=data.max_steps,
        test_command=test_command,
        native_tests=task_obj.get("runtime") in ("c", "cpp"),
        project=expert_runtime.profile(task_obj),
        image=image,
        write_validator=lambda p: _validate_agent_write_path(task_obj, p),
        on_file_written=on_file_written,
        on_event=on_event,
    )
    runner.session_id = sid
    runner.run_root = run_root
    with HARNESS_RUNS_LOCK:
        HARNESS_RUNS[runner.run_id] = runner

    def execute_loop():
        try:
            runner.run()
        finally:
            shutil.rmtree(run_root, ignore_errors=True)
            event_q.put(("finished", None))

    threading.Thread(target=execute_loop, daemon=True).start()

    async def live_stream():
        yield sse_event("start", {"mode": "live", "model": model, "run_id": runner.run_id})
        last_ping = time.monotonic()
        try:
            while True:
                drained = False
                while True:
                    try:
                        kind, payload = event_q.get_nowait()
                    except queue.Empty:
                        break
                    drained = True
                    last_ping = time.monotonic()
                    if kind == "finished":
                        usage = dict(controller.token_usage)
                        steps_trace = _compact_harness_steps(runner.events)
                        if runner.status is RunStatus.COMPLETED:
                            answer = (runner.result or {}).get("summary") or "已完成任务。"
                        elif runner.status is RunStatus.ABORTED:
                            answer = "已停止本次 Agent 执行。"
                            if runner.changed_files:
                                answer += f"（已保存对 {', '.join(runner.changed_files)} 的修改）"
                        elif runner.status is RunStatus.TIMEOUT:
                            answer = f"已达到最大步数限制（{runner.max_steps} 步），执行已停止。"
                        else:
                            answer = f"Agent 执行失败：{runner.error or '未知错误'}"
                        with db() as conn:
                            event(conn, sid, "agent_reply", {
                                "answer": answer,
                                "mode": "live",
                                "model": model,
                                "usage": usage,
                                "changed_files": list(runner.changed_files),
                                "steps": steps_trace,
                                "verification": runner.verification,
                                "status": runner.status.value,
                                "run_id": runner.run_id,
                            })
                            event(conn, sid, "harness_completed", {
                                "run_id": runner.run_id,
                                "mode": "live",
                                "status": runner.status.value,
                                "error": runner.error,
                                "steps": runner.current_step,
                                "changed_files": list(runner.changed_files),
                            })
                        yield sse_event("done", {
                            "answer": answer,
                            "mode": "live",
                            "model": model,
                            "usage": usage,
                            "changed_files": list(runner.changed_files),
                            "steps": steps_trace,
                            "verification": runner.verification,
                            "status": runner.status.value,
                            "run_id": runner.run_id,
                        })
                        return
                    yield sse_event(kind, payload)
                if not drained:
                    if time.monotonic() - last_ping >= 10.0:
                        last_ping = time.monotonic()
                        yield ": keepalive\n\n"
                    await asyncio.sleep(0.05)
        except (asyncio.CancelledError, GeneratorExit):
            runner.abort()
            raise

    return StreamingResponse(live_stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


@app.post("/api/harness/runs")
def start_harness(data: HarnessStart, request: Request):
    row, _ = authorize_session(request, data.session_id)
    require_active(row)
    source = repo_path(data.session_id)
    if not source.exists():
        raise HTTPException(404, "会话工作区不存在")
    task_obj = task_for(row["task_id"], row["task_version"])
    if data.mode == "live":
        if agent_mode() != "live":
            raise HTTPException(400, "未配置 LLM_API_KEY，无法用真实模型驱动 harness")
        controller = QwenModelController(
            readme=task_obj["starter"].get("README.md", ""),
            instruction=data.task,
            editable_files=task_obj["editable"],
        )
    else:
        actions = data.actions or [{"action": "list_files"}, {"action": "finish_task", "arguments": {"summary": "demo completed"}}]
        controller = ScriptedModelController(actions)
    image, test_command = _harness_runtime_config(task_obj)
    _cleanup_harness_runs()
    run_root = _harness_temp_dir()
    shutil.copytree(source, run_root, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
    materialize_assets(task_obj,run_root)
    task_label = data.task.strip() or task_obj.get("title", "")
    runner = HarnessRunner(
        run_root,
        controller,
        task=task_label,
        mode=data.mode,
        max_steps=data.max_steps,
        test_command=test_command,
        native_tests=task_obj.get("runtime") in ("c", "cpp"),
        project=expert_runtime.profile(task_obj),
        image=image,
        write_validator=lambda p: _validate_agent_write_path(task_obj, p),
    )
    runner.session_id = data.session_id
    runner.run_root = run_root
    with HARNESS_RUNS_LOCK:
        HARNESS_RUNS[runner.run_id] = runner

    def execute():
        runner.run()
        try:
            files = {
                p.relative_to(run_root).as_posix(): p.read_text(encoding="utf-8", errors="replace")
                for p in run_root.rglob("*")
                if p.is_file() and is_editable_file_path(task_obj, p.relative_to(run_root).as_posix())
            }
            if runner.status is RunStatus.COMPLETED:
                runner.score = isolated_tests(task_obj, files)
        except Exception as exc:
            runner.score = {"status": "score_error", "summary": f"判分失败：{type(exc).__name__}", "passed": None, "total": None}
        runner.finished_at = time.time()
        shutil.rmtree(run_root, ignore_errors=True)
        with db() as conn:
            event(conn, data.session_id, "harness_completed", {
                "run_id": runner.run_id,
                "mode": data.mode,
                "status": runner.status.value,
                "error": runner.error,
                "steps": runner.current_step,
                "changed_files": runner.changed_files,
                "score": runner.score,
            })

    threading.Thread(target=execute, daemon=True).start()
    return _harness_view(runner)

@app.get("/api/harness/runs/{run_id}")
def read_harness(run_id: str, request: Request): return _harness_view(_harness_get(run_id,request))

@app.get("/api/harness/runs/{run_id}/events")
def read_harness_events(run_id: str, request: Request): return {"run_id":run_id,"events":_harness_view(_harness_get(run_id,request))["events"]}

@app.post("/api/harness/runs/{run_id}/abort")
def abort_harness(run_id: str, request: Request):
    runner=_harness_get(run_id,request)
    if not runner.abort(): raise HTTPException(409,"coding harness 已经结束")
    return _harness_view(runner)


from training import install_training_routes  # noqa: E402
install_training_routes(app)
model_manager.install_routes(app, sys.modules[__name__], model_profiles)
