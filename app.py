"""TraceLab AI Coding exam platform with SQLite/PostgreSQL and Redis fallback."""
import ast
import asyncio
import hashlib
import hmac
import difflib
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from tasks import TASKS, get_task, public_task, recommend_tasks
from harness import HarnessEvent, HarnessRunner, RunStatus, ScriptedModelController, TERMINAL_STATES

ROOT = Path(__file__).resolve().parent
# Read secrets from .env in the project root. Host environment wins if already set.
load_dotenv(dotenv_path=ROOT / ".env", override=False)
DEFAULT_LLM_MODEL = "qwen-flash"
DEFAULT_LLM_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def llm_settings():
    """Never include the key itself in API responses, events or logs."""
    return {
        "api_key": os.getenv("LLM_API_KEY", "").strip(),
        "model": os.getenv("LLM_MODEL", DEFAULT_LLM_MODEL).strip() or DEFAULT_LLM_MODEL,
        "base_url": os.getenv("LLM_BASE_URL", DEFAULT_LLM_BASE_URL).strip().rstrip("/"),
    }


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


def db():
    if USING_POSTGRES:
        return PostgresConnection()
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def setup_postgres():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, username TEXT NOT NULL, display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL, password_salt TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('candidate','examiner')), created_at TEXT NOT NULL,
            locale TEXT NOT NULL DEFAULT 'zh-CN')""")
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
            auto_submitted INTEGER NOT NULL DEFAULT 0)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS events (
            id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, session_id TEXT NOT NULL,
            at TEXT NOT NULL, type TEXT NOT NULL, detail TEXT NOT NULL, prev_hash TEXT, event_hash TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS test_jobs (
            session_id TEXT PRIMARY KEY, state TEXT NOT NULL, position INTEGER,
            created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT, error TEXT)""")
        for sql in ("CREATE INDEX IF NOT EXISTS idx_sessions_exam_code ON sessions(exam_code)",
                    "CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id)",
                    "CREATE INDEX IF NOT EXISTS idx_sessions_creator ON sessions(created_by_user_id)",
                    "CREATE INDEX IF NOT EXISTS idx_auth_user ON auth_sessions(user_id)"):
            conn.execute(sql)
        conn.execute("UPDATE test_jobs SET state='interrupted',finished_at=? WHERE state IN ('queued','running')", (now(),))


def setup_db():
    if USING_POSTGRES:
        setup_postgres()
        return
    with db() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY, task_id TEXT NOT NULL, created_at TEXT NOT NULL,
            status TEXT NOT NULL, files TEXT NOT NULL, notes TEXT NOT NULL,
            last_result TEXT, submission TEXT)""")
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
            password_salt TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('candidate','examiner')),
            created_at TEXT NOT NULL)""")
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
        session_columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
        p0_migrations = {
            "exam_template_id": "TEXT", "deadline_at": "TEXT", "valid_from": "TEXT",
            "valid_until": "TEXT", "max_attempts": "INTEGER NOT NULL DEFAULT 1",
            "assigned_user_ids": "TEXT NOT NULL DEFAULT '[]'", "revoked_at": "TEXT",
            "paused_at": "TEXT", "pause_remaining_seconds": "INTEGER",
            "revision": "INTEGER NOT NULL DEFAULT 0", "auto_submitted": "INTEGER NOT NULL DEFAULT 0",
        }
        for name, definition in p0_migrations.items():
            if name not in session_columns:
                conn.execute(f"ALTER TABLE sessions ADD COLUMN {name} {definition}")
        conn.execute("""CREATE TABLE IF NOT EXISTS test_jobs (
            session_id TEXT PRIMARY KEY, state TEXT NOT NULL, position INTEGER,
            created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT, error TEXT)""")
        conn.execute("UPDATE test_jobs SET state='interrupted',finished_at=? WHERE state IN ('queued','running')",
                     (datetime.now(timezone.utc).isoformat(timespec="seconds"),))


setup_db()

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
            "locale": row["locale"] if "locale" in row.keys() else "zh-CN"}


def password_digest(password, salt_hex=None):
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 240_000)
    return salt.hex(), digest.hex()


def current_user(request, required=True):
    token = request.cookies.get(AUTH_COOKIE, "")
    if token:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with db() as conn:
            row = conn.execute("""SELECT u.* FROM auth_sessions a JOIN users u ON u.id=a.user_id
                WHERE a.token_hash=? AND a.expires_at>?""", (token_hash, now())).fetchone()
        if row:
            return row
    if required:
        raise HTTPException(401, "请先登录")
    return None


def require_role(request, role):
    user = current_user(request)
    if user["role"] != role:
        name = "考官" if role == "examiner" else "考生"
        raise HTTPException(403, f"该功能仅限{name}账号")
    return user


def authorize_session(request, sid, examiner_read=False):
    user = current_user(request)
    row = row_or_404(sid)
    if user["role"] == "examiner" and examiner_read:
        return row, user
    if user["role"] != "candidate" or row["user_id"] != user["id"]:
        raise HTTPException(403, "你无权访问该考试记录")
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


def commit_session_file(sid, path, content):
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
            git_run(sid, "commit", "-q", "-m", f"自动保存：{path}")


def row_or_404(sid):
    with db() as conn:
        r = conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    if not r:
        raise HTTPException(404, "考试会话不存在")
    return r


def parse_time(value):
    return datetime.fromisoformat(value) if value else None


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
    score = score_session(events, result, r["notes"])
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


def session_view(sid):
    r = enforce_deadline(sid)
    task = get_task(r["task_id"])
    files = json.loads(r["files"])
    entry_file = task["entry"]["file"]
    edits = difflib.unified_diff(task["starter"][entry_file].splitlines(), files[entry_file].splitlines(),
                                 fromfile=f"original/{entry_file}", tofile=f"current/{entry_file}", lineterm="")
    events = timeline(sid)
    ai_used = sum(1 for item in events if item["type"] == "agent_prompt")
    submission = json.loads(r["submission"]) if r["submission"] else None
    submission_integrity = True
    if submission:
        signature = submission.pop("integrity_signature", None)
        signed = json.dumps(submission, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        expected = hmac.new(APP_SECRET, f"{sid}\n{signed}".encode(), hashlib.sha256).hexdigest()
        submission_integrity = bool(signature and hmac.compare_digest(signature, expected))
        submission["integrity_signature"] = signature
    return {
        "id": sid, "candidate_name": r["candidate_name"], "task": public_task(task),
        "exam_code": r["exam_code"], "status": r["status"], "created_at": r["created_at"],
        "started_at": r["joined_at"] or r["created_at"],
        "duration_minutes": r["duration_minutes"], "ai_limit": r["ai_limit"], "ai_used": ai_used,
        "deadline_at": effective_deadline(r), "remaining_seconds": remaining_seconds(r),
        "revision": r["revision"], "auto_submitted": bool(r["auto_submitted"]),
        "files": files, "notes": r["notes"],
        "last_result": json.loads(r["last_result"]) if r["last_result"] else None,
        "submission": submission,
        "diff": "\n".join(edits), "events": events,
        "agent_mode": agent_mode(),
        "agent_model": llm_settings()["model"] if agent_mode() == "live" else None,
        "docker_available": bool(shutil.which("docker")),
        "audit_integrity": verify_event_chain(sid),
        "submission_integrity": submission_integrity,
        "repository_available": (repo_path(sid) / ".git").exists(),
    }


class SaveFile(BaseModel):
    path: str
    content: str = Field(max_length=100_000)
    revision: int | None = Field(default=None, ge=0)


class Notes(BaseModel):
    text: str = Field(max_length=10_000)


class AgentPrompt(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)


class CreateSession(BaseModel):
    candidate_name: str = Field(default="未命名候选人", min_length=1, max_length=60)


class CreateExam(BaseModel):
    task_id: str = Field(default=TASKS[0]["id"], min_length=1, max_length=80)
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
    exam_code: str = Field(min_length=4, max_length=12)
    candidate_name: str | None = Field(default=None, max_length=60)


class RegisterAccount(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_\-]+$")
    display_name: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=6, max_length=128)
    role: str = Field(pattern=r"^(candidate|examiner)$")
    locale: str = Field(default="zh-CN", pattern=r"^(zh-CN|en)$")


class LoginAccount(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class LocaleUpdate(BaseModel):
    locale: str = Field(pattern=r"^(zh-CN|en)$")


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
        return RedirectResponse("/examiner" if user["role"] == "examiner" else "/")
    return FileResponse(ROOT / "static" / "login.html")


@app.post("/api/auth/register")
def register(data: RegisterAccount, response: Response):
    username = data.username.strip()
    display_name = data.display_name.strip()
    if not display_name:
        raise HTTPException(422, "请填写姓名")
    salt, digest = password_digest(data.password)
    user_id = str(uuid.uuid4())
    with db() as conn:
        if conn.execute("SELECT 1 FROM users WHERE LOWER(username)=LOWER(?)", (username,)).fetchone():
            raise HTTPException(409, "用户名已注册，请直接登录")
        conn.execute("""INSERT INTO users
            (id,username,display_name,password_hash,password_salt,role,created_at,locale)
            VALUES(?,?,?,?,?,?,?,?)""",
            (user_id, username, display_name, digest, salt, data.role, now(), data.locale))
        create_login(conn, user_id, response)
    return {"id": user_id, "username": username, "display_name": display_name,
            "role": data.role, "locale": data.locale,
            "redirect": "/examiner" if data.role == "examiner" else "/"}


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
        create_login(conn, user["id"], response)
    with LOGIN_FAILURES_LOCK:
        LOGIN_FAILURES.pop(key, None)
    result = public_user(user)
    result["redirect"] = "/examiner" if user["role"] == "examiner" else "/"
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
    return public_user(current_user(request))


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
    if user["role"] == "examiner":
        return RedirectResponse("/examiner")
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/examiner")
def examiner_index(request: Request):
    user = current_user(request, required=False)
    if not user:
        return RedirectResponse("/login")
    if user["role"] != "examiner":
        return RedirectResponse("/")
    return FileResponse(ROOT / "static" / "examiner.html")


@app.get("/api/health")
def health():
    return {"ok": True, "docker_available": bool(shutil.which("docker")),
            "database_backend": "postgresql" if USING_POSTGRES else "sqlite",
            "test_queue_backend": TEST_QUEUE_BACKEND,
            "agent_mode": agent_mode(),
            "agent_model": llm_settings()["model"] if agent_mode() == "live" else None}


@app.post("/api/admin/backup")
def create_backup(request: Request):
    require_role(request, "examiner")
    backup_dir = DB_PATH.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    if USING_POSTGRES:
        target = backup_dir / f"exam-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
        payload = {}
        with db() as conn:
            for table in ("users", "auth_sessions", "sessions", "events", "test_jobs"):
                payload[table] = list(conn.execute(f"SELECT * FROM {table}").fetchall())
        target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        target.chmod(0o600)
        return {"ok": True, "file": target.name, "bytes": target.stat().st_size,
                "note": "生产环境还应配置 pg_dump 和异地备份"}
    target = backup_dir / f"exam-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.db"
    source = db()
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    target.chmod(0o600)
    return {"ok": True, "file": target.name, "bytes": target.stat().st_size}


@app.get("/api/tasks")
def tasks(request: Request, role: str | None = None, level: str | None = None, type: str | None = None):
    current_user(request)
    result = TASKS
    if role:
        result = [t for t in result if t["role"] == role]
    if level:
        result = [t for t in result if t["level"] == level]
    if type:
        result = [t for t in result if t["type"] == type]
    return [public_task(t) for t in result]


@app.get("/api/tasks/recommend")
def recommend(request: Request, role: str = ""):
    require_role(request, "examiner")
    return recommend_tasks(role)


@app.get("/api/sessions")
def list_sessions(request: Request):
    require_role(request, "examiner")
    with db() as conn:
        rows = conn.execute("""SELECT s.id,s.candidate_name,s.exam_code,s.duration_minutes,s.ai_limit,
            s.created_at,s.joined_at,s.status,s.last_result,s.submission,
            COUNT(e.id) AS event_count,MAX(e.at) AS updated_at
            FROM sessions s LEFT JOIN events e ON e.session_id=s.id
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
    require_role(request, "examiner")
    with db() as conn:
        users = conn.execute("SELECT id,username,display_name,created_at FROM users WHERE role='candidate' ORDER BY created_at DESC").fetchall()
        rows = conn.execute("""SELECT id,user_id,task_id,exam_code,status,created_at,joined_at,submission
            FROM sessions WHERE user_id IS NOT NULL ORDER BY created_at DESC""").fetchall()
    by_user = {}
    for row in rows:
        task = get_task(row["task_id"])
        by_user.setdefault(row["user_id"], []).append({
            "id": row["id"], "exam_code": row["exam_code"], "status": row["status"],
            "created_at": row["created_at"], "started_at": row["joined_at"],
            "submitted_at": json.loads(row["submission"])["at"] if row["submission"] else None,
            "task_title": task["title"], "task_role": task["role"],
        })
    return [{**dict(user), "attended": bool(by_user.get(user["id"])),
             "exam_count": len(by_user.get(user["id"], [])), "exams": by_user.get(user["id"], [])}
            for user in users]


@app.get("/api/my/exams")
def my_exams(request: Request):
    user = require_role(request, "candidate")
    with db() as conn:
        rows = conn.execute("""SELECT id,task_id,exam_code,status,created_at,joined_at,submission
            FROM sessions WHERE user_id=? ORDER BY created_at DESC""", (user["id"],)).fetchall()
    return [{"id": r["id"], "exam_code": r["exam_code"], "status": r["status"],
             "created_at": r["created_at"], "started_at": r["joined_at"],
             "submitted_at": json.loads(r["submission"])["at"] if r["submission"] else None,
             "task_title": get_task(r["task_id"])["title"], "task_role": get_task(r["task_id"])["role"]}
            for r in rows]


def new_exam_code(conn):
    for _ in range(10):
        code = secrets.token_hex(4).upper()
        if not conn.execute("SELECT 1 FROM sessions WHERE exam_code=?", (code,)).fetchone():
            return code
    raise HTTPException(500, "无法生成考试码，请重试")


@app.post("/api/exams")
def create_exam(data: CreateExam, request: Request):
    user = require_role(request, "examiner")
    task = get_task(data.task_id)
    sid = str(uuid.uuid4())
    with db() as conn:
        code = new_exam_code(conn)
        if data.valid_from and data.valid_until and data.valid_until <= data.valid_from:
            raise HTTPException(422, "考试结束时间必须晚于开始时间")
        if data.candidate_user_ids:
            placeholders = ",".join("?" for _ in data.candidate_user_ids)
            count = conn.execute(f"SELECT COUNT(*) AS count FROM users WHERE role='candidate' AND id IN ({placeholders})",
                                 data.candidate_user_ids).fetchone()["count"]
            if count != len(set(data.candidate_user_ids)):
                raise HTTPException(422, "指定的考生账号中包含无效项")
        conn.execute("""INSERT INTO sessions
            (id,task_id,created_at,status,files,notes,last_result,submission,candidate_name,
             exam_code,duration_minutes,ai_limit,joined_at,created_by_user_id,valid_from,valid_until,
             max_attempts,assigned_user_ids)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, data.task_id, now(), "waiting", json.dumps(task["starter"], ensure_ascii=False), "", None, None,
             "等待候选人", code, data.duration_minutes, data.ai_limit, None, user["id"],
             data.valid_from.isoformat() if data.valid_from else None,
             data.valid_until.isoformat() if data.valid_until else None, data.max_attempts,
             json.dumps(list(dict.fromkeys(data.candidate_user_ids)))))
        event(conn, sid, "exam_created", {"task_id": data.task_id, "duration_minutes": data.duration_minutes,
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
    if not r:
        raise HTTPException(404, "考试码不存在，请联系考官确认")
    if r["revoked_at"]:
        raise HTTPException(410, "该考试码已被撤销")
    current = datetime.now(timezone.utc)
    if parse_time(r["valid_from"]) and current < parse_time(r["valid_from"]):
        raise HTTPException(403, "考试尚未到可进入时间")
    if parse_time(r["valid_until"]) and current > parse_time(r["valid_until"]):
        raise HTTPException(410, "考试码已过期")
    assigned = json.loads(r["assigned_user_ids"] or "[]")
    if assigned and user["id"] not in assigned:
        raise HTTPException(403, "你不在该考试的指定考生名单中")
    with db() as conn:
        attempts = conn.execute("SELECT COUNT(*) AS count FROM sessions WHERE exam_template_id=? AND user_id=?",
                                (r["id"], user["id"])).fetchone()["count"]
    if attempts >= r["max_attempts"]:
        raise HTTPException(409, "已达到该考试的最大参加次数")
    task = get_task(r["task_id"])
    return {
        "exam_code": code,
        "pending_count": 1,
        "task": public_task(task),
        "duration_minutes": r["duration_minutes"],
        "ai_limit": r["ai_limit"],
    }


@app.post("/api/exams/join")
def join_exam(data: JoinExam, request: Request):
    user = require_role(request, "candidate")
    code = data.exam_code.strip().upper()
    name = user["display_name"]
    with db() as conn:
        r = conn.execute("SELECT * FROM sessions WHERE exam_code=? AND status='waiting' ORDER BY created_at LIMIT 1", (code,)).fetchone()
        if not r:
            raise HTTPException(404, "考试码不存在，请联系考官确认")
        if r["revoked_at"]:
            raise HTTPException(410, "该考试码已被撤销")
        current = datetime.now(timezone.utc)
        if parse_time(r["valid_from"]) and current < parse_time(r["valid_from"]):
            raise HTTPException(403, "考试尚未到可进入时间")
        if parse_time(r["valid_until"]) and current > parse_time(r["valid_until"]):
            raise HTTPException(410, "考试码已过期")
        assigned = json.loads(r["assigned_user_ids"] or "[]")
        if assigned and user["id"] not in assigned:
            raise HTTPException(403, "你不在该考试的指定考生名单中")
        attempts = conn.execute("SELECT COUNT(*) AS count FROM sessions WHERE exam_template_id=? AND user_id=?",
                                (r["id"], user["id"])).fetchone()["count"]
        if attempts >= r["max_attempts"]:
            raise HTTPException(409, "已达到该考试的最大参加次数")
        started_at = now()
        deadline_at = (datetime.now(timezone.utc) + timedelta(minutes=r["duration_minutes"])).isoformat(timespec="seconds")
        sid = str(uuid.uuid4())
        conn.execute("""INSERT INTO sessions
            (id,task_id,created_at,status,files,notes,last_result,submission,candidate_name,
             exam_code,duration_minutes,ai_limit,joined_at,user_id,created_by_user_id,exam_template_id,deadline_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, r["task_id"], started_at, "active", r["files"], "", None, None,
             name, r["exam_code"], r["duration_minutes"], r["ai_limit"], started_at,
             user["id"], r["created_by_user_id"], r["id"], deadline_at))
        event(conn, sid, "exam_started", {"title": get_task(r["task_id"])["title"], "candidate_name": name,
                                           "exam_template_id": r["id"]})
    init_session_repo(sid, json.loads(r["files"]))
    return session_view(sid)


@app.post("/api/sessions")
def create_session(request: Request, data: CreateSession | None = None):
    user = require_role(request, "candidate")
    sid = str(uuid.uuid4())
    candidate_name = user["display_name"]
    task = TASKS[0]
    with db() as conn:
        conn.execute("""INSERT INTO sessions
            (id,task_id,created_at,status,files,notes,last_result,submission,candidate_name,
             duration_minutes,ai_limit,joined_at,user_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, task["id"], now(), "active", json.dumps(task["starter"], ensure_ascii=False), "", None, None,
             candidate_name, task["duration_minutes"], 10, now(), user["id"]))
        event(conn, sid, "exam_started", {"title": task["title"], "candidate_name": candidate_name})
    init_session_repo(sid, task["starter"])
    return session_view(sid)


@app.get("/api/sessions/{sid}")
def read_session(sid: str, request: Request):
    authorize_session(request, sid, examiner_read=True)
    return session_view(sid)


@app.post("/api/exams/{sid}/control")
def control_exam(sid: str, data: ExamControl, request: Request):
    user = require_role(request, "examiner")
    r = row_or_404(sid)
    if r["created_by_user_id"] and r["created_by_user_id"] != user["id"]:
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
    task = get_task(r["task_id"])
    if path not in task["editable"] or not re.fullmatch(r"[0-9a-f]{7,40}", commit_id):
        raise HTTPException(400, "无效的代码版本或文件")
    root = repo_path(sid)
    if not (root / ".git").exists():
        raise HTTPException(404, "该考试没有代码版本记录")
    result = git_run(sid, "show", f"{commit_id}:{path}", check=False)
    if not result:
        raise HTTPException(404, "代码版本不存在")
    return {"commit": commit_id, "path": path, "content": result}


@app.put("/api/sessions/{sid}/file")
def save_file(sid: str, data: SaveFile, request: Request):
    r, _ = authorize_session(request, sid)
    r = require_active(r)
    if data.revision is not None and data.revision != r["revision"]:
        raise HTTPException(409, detail={"message": "服务器上已有更新版本，请先合并再保存", "revision": r["revision"],
                                         "files": json.loads(r["files"])})
    task = get_task(r["task_id"])
    if data.path not in task["editable"]:
        raise HTTPException(403, "该文件只读")
    files = json.loads(r["files"])
    old = files[data.path]
    if old != data.content:
        files[data.path] = data.content
        diff = list(difflib.unified_diff(old.splitlines(), data.content.splitlines(), lineterm=""))
        added = sum(1 for x in diff if x.startswith("+") and not x.startswith("+++"))
        removed = sum(1 for x in diff if x.startswith("-") and not x.startswith("---"))
        with db() as conn:
            conn.execute("UPDATE sessions SET files=?,revision=revision+1 WHERE id=?", (json.dumps(files, ensure_ascii=False), sid))
            event(conn, sid, "code_edited", {"path": data.path, "added": added,
                                             "removed": removed, "diff": "\n".join(diff)[:6000]})
        commit_session_file(sid, data.path, data.content)
    return {"ok": True, "revision": row_or_404(sid)["revision"]}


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


async def call_qwen(messages, max_tokens=900):
    """Server-side Alibaba Cloud Bailian Chat Completions request.

    Deliberately no fallback to demo on API errors: failures are visible rather
    than being misrepresented as successful calls to a real model.
    """
    config = llm_settings()
    if not config["api_key"]:
        raise HTTPException(400, "没有配置 API Key。请在项目根目录 .env 的 LLM_API_KEY 填入百炼密钥，然后重启服务。")
    headers = {"Authorization": f"Bearer {config['api_key']}"}
    payload = {
        "model": config["model"],
        "temperature": 0.3,
        "max_tokens": max_tokens,
        "stream": False,
        "messages": messages,
    }
    try:
        async with httpx.AsyncClient(timeout=35.0, trust_env=True) as client:
            response = await client.post(config["base_url"] + "/chat/completions", headers=headers, json=payload)
            response.raise_for_status()
            body = response.json()
            answer = body["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("Empty model response")
            usage = body.get("usage") or {}
            token_usage = {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                           if isinstance(usage.get(k), int)} if isinstance(usage, dict) else {}
            return answer[:10000], token_usage
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        explanations = {
            400: "请求参数或模型名称有误，请检查 .env 的 LLM_MODEL。",
            401: "API Key 错误，或 Key 与 API 地址的地域不匹配。",
            402: "账号计费或余额存在问题，请检查百炼控制台。",
            403: "该 Key 没有权限调用模型，请检查模型授权。",
            404: "模型或接口地址不存在，请检查模型名称和 LLM_BASE_URL。",
            429: "请求过于频繁或触发限流，请稍后重试。",
        }
        raise HTTPException(502, f"千问 API 返回 {status}：{explanations.get(status, '请检查百炼控制台和模型配置。')}") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "千问 API 请求超时。请检查网络后重试。") from exc
    except (httpx.RequestError, KeyError, IndexError, ValueError, TypeError) as exc:
        # Never include provider response bodies, request headers or API key.
        raise HTTPException(502, "调用千问失败：请检查网络、模型名称和 API 地址。") from exc


async def live_agent_reply(prompt, code, notes, task):
    readme = task["starter"].get("README.md", "")
    messages = [
        {"role": "system", "content": (
            "你是 AI Coding 考试中的编程助手，擅长 Python 调试与代码理解。"
            "根据题目和候选人的当前代码回答问题，帮助形成假设、提出验证策略。"
            "不会自动执行测试、修改文件或访问候选人本地文件系统。"
            "不能声称已经执行未执行的代码。用中文简洁回答。")},
        {"role": "user", "content": f"题目要求:\n{readme[:2200]}\n当前代码:\n{code[:12000]}\n候选人分析:\n{notes[:1000]}\n问题:\n{prompt}"},
    ]
    return await call_qwen(messages)


@app.post("/api/llm/check")
async def check_llm_connection(request: Request):
    """Small paid live API call to verify key, endpoint and model."""
    require_role(request, "candidate")
    if agent_mode() != "live":
        raise HTTPException(400, "尚未配置 API Key：请编辑根目录 .env，并重启后再检测。")
    _, usage = await call_qwen([{"role": "user", "content": "请只回复：连接成功"}], max_tokens=24)
    return {"ok": True, "model": llm_settings()["model"], "usage": usage}


@app.post("/api/sessions/{sid}/agent")
async def ask_agent(sid: str, data: AgentPrompt, request: Request):
    r, _ = authorize_session(request, sid)
    require_active(r)
    used = sum(1 for item in timeline(sid) if item["type"] == "agent_prompt")
    if used >= r["ai_limit"]:
        raise HTTPException(429, f"AI 使用次数已达到考官设置的上限（{r['ai_limit']} 次）")
    files = json.loads(r["files"])
    task = get_task(r["task_id"])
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


def structural_check(code, entry_function, runtime="python"):
    """Syntax-only check; never executes untrusted candidate code."""
    if runtime == "node":
        pattern = rf"\b(?:function|class)\s+{re.escape(entry_function)}\b"
        if not re.search(pattern, code):
            return {"status": "structural", "summary": f"结构校验：找不到 {entry_function} 函数/类。未执行测试。", "passed": None, "total": None, "output": ""}
        return {"status": "structural", "summary": "入口函数检查通过。但 Docker 不可用，未实际运行任何测试。", "passed": None, "total": None, "output": ""}
    try:
        tree = ast.parse(code)
    except SyntaxError as ex:
        return {"status": "syntax_error", "summary": f"语法错误：第 {ex.lineno} 行 - {ex.msg}", "passed": None, "total": None, "output": ""}
    funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == entry_function]
    if not funcs:
        return {"status": "structural", "summary": f"结构校验：找不到 {entry_function} 函数/类。未执行测试。", "passed": None, "total": None, "output": ""}
    return {"status": "structural", "summary": "语法与入口函数检查通过。但 Docker 不可用，未实际运行任何测试。", "passed": None, "total": None, "output": ""}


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
        # 2) 用考生当前内容覆盖可编辑文件
        for path in task["editable"]:
            (work / path).write_text(files.get(path, ""), encoding="utf-8")
        # 3) 写隐藏测试（绝不暴露给考生）
        hidden = work / task.get("hidden_test_path", "tests/test_hidden.py")
        hidden.parent.mkdir(parents=True, exist_ok=True)
        hidden.write_text(task["hidden_tests"], encoding="utf-8")
        # IMPORTANT: no host subprocess of candidate code. Container requires local Docker daemon.
        image = task.get("image", PYTHON_RUNNER_IMAGE if runtime == "python" else "node:22-slim")
        test_command = task.get("test_command", ["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])
        cmd = ["docker", "run", "--rm", "--pull=never", "--network=none",
               "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--memory=128m", "--memory-swap=128m", "--cpus=0.5", "--pids-limit=64",
               "--user=65534:65534", "--tmpfs=/tmp:rw,nosuid,noexec,size=16m",
               "--mount", f"type=bind,src={work},dst=/workspace,readonly",
               "--workdir", "/workspace", "-e", "PYTHONDONTWRITEBYTECODE=1",
               image, *test_command]
        start = time.monotonic()
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=18, check=False)
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "summary": "执行超时（18 秒）", "passed": 0, "total": 10, "output": ""}
        except OSError:
            return check
        output = (p.stdout + "\n" + p.stderr)[-9000:]
        # Match unittest summary, where failure and error are not part of OK.
        if runtime == "node":
            total_match = re.search(r"# tests (\d+)", output)
            pass_match = re.search(r"# pass (\d+)", output)
            total = int(total_match.group(1)) if total_match else None
            passed = int(pass_match.group(1)) if pass_match else None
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
        if total is None:
            hint = ("请先运行 ./start.sh 构建评测镜像。" if runtime == "python"
                    else f"请先拉取 {image} 镜像。")
            return {"status": "runner_error", "summary": f"Docker 启动失败或测试无法执行，{hint}", "passed": None, "total": None, "output": output}
        return {"status": "passed" if p.returncode == 0 else "failed",
                "summary": f"{passed}/{total} 项测试通过 · {time.monotonic()-start:.1f}s",
                "passed": passed, "total": total, "output": output}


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
    task = get_task(r["task_id"])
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


def score_session(events, result, notes):
    runs = [e for e in events if e["type"] == "tests_ran"]
    edits = [e for e in events if e["type"] == "code_edited"]
    prompts = [e for e in events if e["type"] == "agent_prompt" and e["detail"].get("mode") == "live"]
    replies = [e for e in events if e["type"] == "agent_reply" and e["detail"].get("mode") == "live"]
    ai_eligible = agent_mode() == "live" or bool(prompts or replies)
    has_real_test = bool(result and result.get("total"))
    result_score = round(40 * result["passed"] / result["total"], 1) if has_real_test else None
    # Observable evidence heuristics; not an assessment of cognitive ability.
    details = {
        "problem_analysis": 10 if len(notes.strip()) >= 30 else 0,
        "reproduction": 10 if runs and edits and runs[0]["id"] < edits[0]["id"] and runs[0]["detail"]["total"] else 0,
        "iterative_validation": 10 if (edits and any(e["id"] > edits[0]["id"] and e["detail"]["total"] for e in runs)) else 0,
        "ai_use": 8 if prompts and replies else 0,
        "ai_verification": 12 if replies and any(e["id"] > replies[-1]["id"] and e["detail"]["total"] for e in runs) else 0,
    }
    process_score = details["problem_analysis"] + details["reproduction"] + details["iterative_validation"]
    agent_score = details["ai_use"] + details["ai_verification"] if ai_eligible else None
    evaluated_max = 30 + (40 if result_score is not None else 0) + (20 if agent_score is not None else 0)
    return {"result": result_score, "process": process_score, "agent": agent_score,
            "quality": None, "auto_subtotal": round((result_score or 0) + process_score + (agent_score or 0), 1),
            "max_auto": evaluated_max, "framework_auto_max": 90, "details": details,
            "remark": "结果分需 Docker 真正执行测试；模拟 Agent 不能计为真实 AI 协作分；过程与协作的规则分仅供证据初评。工程质量 10 分待人工复核，不应用于正式招聘决定。"}


@app.post("/api/sessions/{sid}/submit")
def submit(sid: str, request: Request):
    r, _ = authorize_session(request, sid)
    if r["status"] == "submitted":
        return session_view(sid)
    finalize_submission(sid)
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
    """用真实模型（百炼 Qwen）驱动 harness：每步根据题目、工作区与历史返回一个结构化动作。"""
    ACTION_SCHEMA = (
        "可用动作（每步只输出一个 JSON 对象，不要输出 JSON 以外的文字）：\n"
        '{"action":"list_files","arguments":{}}\n'
        '{"action":"read_file","arguments":{"path":"相对路径"}}\n'
        '{"action":"write_file","arguments":{"path":"相对路径","content":"完整文件内容"}}\n'
        '{"action":"run_command","arguments":{"command":["命令","参数",...]}}\n'
        '{"action":"run_tests","arguments":{}}\n'
        '{"action":"finish_task","arguments":{"summary":"完成说明"}}\n'
    )

    def __init__(self, readme=""):
        self.readme = readme or ""
        self.token_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    def next_action(self, context, history):
        if agent_mode() != "live":
            raise RuntimeError("未配置 LLM_API_KEY，无法用真实模型驱动 harness")
        system = (
            "你是 AI Coding 平台里的自主编程 Agent，要独立完成一道编程题。"
            "通过调用工具观察和修改工作区、运行测试，最终在所有测试通过后调用 finish_task。"
            "工作流程：1) 先用 read_file 阅读需要修改的代码和测试文件；2) 用 run_tests 复现当前失败用例；"
            "3) 用 write_file 写入修复后的完整代码；4) 再次用 run_tests 验证通过；5) 调用 finish_task 总结修改。"
            "注意：write_file 的 content 必须是完整文件内容，JSON 必须合法转义。"
            "\n\n" + self.ACTION_SCHEMA
        )
        files = context.get("files") or []
        user = (
            f"题目：{context.get('task', '')}\n"
            f"题目说明(README)：\n{self.readme[:2500]}\n"
            "当前工作区文件：\n" + ("\n".join(str(f) for f in files[:200]) or "(空)") + "\n"
            f"执行历史：\n{self._recent_history(history)}\n"
            "请输出下一步要执行的一个动作（只输出 JSON 对象）。"
        )
        answer, usage = asyncio.run(call_qwen(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=2400,
        ))
        if isinstance(usage, dict):
            for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
                if isinstance(usage.get(k), int):
                    self.token_usage[k] += usage[k]
        return self._parse_action(answer)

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
        if tool == "read_file":
            content = str(result.get("content", ""))
            suffix = "\n...(已截断)" if len(content) > 4000 or result.get("truncated") else ""
            return f"path={result.get('path')}\n```text\n{content[:4000]}{suffix}\n```"
        if tool == "write_file":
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
                lines.append(f"[步骤{d.get('step', '?')} 动作格式错误，请严格输出合法 JSON] {QwenModelController._summarize(d.get('error'), 600)}")
            elif e.type == "model_action":
                act = d.get("action", "?")
                args = d.get("arguments") or {}
                if act == "write_file":
                    lines.append(f"[步骤{d.get('step', '?')} 动作 write_file] path={args.get('path')} ({len(str(args.get('content', '')))} chars)")
                else:
                    lines.append(f"[步骤{d.get('step', '?')} 动作 {act}] {QwenModelController._summarize(args, 400)}")
        return "\n".join(lines) or "(无)"

    @staticmethod
    def _parse_action(text):
        text = (text or "").strip()
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"模型未返回 JSON 动作：{text[:500]}")
        raw = text[start:end + 1]
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"模型动作 JSON 解析失败：{raw[:500]}") from exc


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
    runtime = task.get("runtime", "python")
    image = task.get("image", PYTHON_RUNNER_IMAGE if runtime == "python" else "node:22-slim")
    test_command = task.get("test_command", ["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])
    return image, test_command


def _cleanup_harness_runs(grace_seconds=300):
    now_ = time.time()
    with HARNESS_RUNS_LOCK:
        stale = [rid for rid, r in HARNESS_RUNS.items()
                 if getattr(r, "finished_at", None) and now_ - r.finished_at > grace_seconds]
        for rid in stale:
            HARNESS_RUNS.pop(rid, None)


@app.post("/api/harness/runs")
def start_harness(data: HarnessStart, request: Request):
    row, _ = authorize_session(request, data.session_id)
    require_active(row)
    source = repo_path(data.session_id)
    if not source.exists():
        raise HTTPException(404, "会话工作区不存在")
    task_obj = get_task(row["task_id"])
    if data.mode == "live":
        if agent_mode() != "live":
            raise HTTPException(400, "未配置 LLM_API_KEY，无法用真实模型驱动 harness")
        controller = QwenModelController(readme=task_obj["starter"].get("README.md", ""))
    else:
        actions = data.actions or [{"action": "list_files"}, {"action": "finish_task", "arguments": {"summary": "demo completed"}}]
        controller = ScriptedModelController(actions)
    image, test_command = _harness_runtime_config(task_obj)
    _cleanup_harness_runs()
    run_root = REPO_ROOT / "harness_runs" / str(uuid.uuid4())
    run_root.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, run_root, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
    task_label = data.task.strip() or task_obj.get("title", "")
    runner = HarnessRunner(
        run_root,
        controller,
        task=task_label,
        mode=data.mode,
        max_steps=data.max_steps,
        test_command=test_command,
        image=image,
    )
    runner.session_id = data.session_id
    runner.run_root = run_root
    with HARNESS_RUNS_LOCK:
        HARNESS_RUNS[runner.run_id] = runner

    def execute():
        runner.run()
        try:
            files = {
                p: (run_root / p).read_text(encoding="utf-8", errors="replace")
                for p in task_obj["editable"] if (run_root / p).exists()
            }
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
