import asyncio
import sqlite3
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx
import pytest
import redis
from fastapi import HTTPException

from tasks import ROLE_TYPE_PREF, TASKS, public_task, recommend_tasks


@pytest.mark.parametrize(("source", "entry", "runtime", "status", "summary"), [
    ("def calculate_total(\n", "calculate_total", "python", "syntax_error", "\u8bed\u6cd5\u9519\u8bef"),
    ("print('hi')", "calculate_total", "python", "structural", "\u627e\u4e0d\u5230 calculate_total"),
    ("class LRUCache: pass", "LRUCache", "python", "structural", "\u68c0\u67e5\u901a\u8fc7"),
    ("def two_sum(a, b): pass", "calculate_total", "python", "structural", "\u627e\u4e0d\u5230 calculate_total"),
    ("long long sum_array(const int *v, size_t n) { return 0; }", "sum_array", "c", "structural", "\u68c0\u67e5\u901a\u8fc7"),
    ("int main(void) { return 0; }", "sum_array", "c", "structural", "\u627e\u4e0d\u5230"),
    ("std::vector<int> stable_unique(const std::vector<int>& v) { return v; }", "stable_unique", "cpp", "structural", "\u68c0\u67e5\u901a\u8fc7"),
])
def test_structural_check(isolated_app, source, entry, runtime, status, summary):
    result = isolated_app.structural_check(source, entry, runtime)
    assert result["status"] == status
    assert summary in result["summary"]
    assert result["passed"] is result["total"] is None


def test_structural_check_does_not_execute_top_level_code(isolated_app):
    result = isolated_app.structural_check(
        "raise RuntimeError('executed')\ndef solve(): pass", "solve",
    )
    assert result["status"] == "structural"
    assert "\u68c0\u67e5\u901a\u8fc7" in result["summary"]


@pytest.mark.parametrize(
    ("visible_passed", "hidden_passed", "result_score", "result_visible", "result_hidden", "subtotal"),
    [
        (4, 4, 56.7, 30, 26.7, 71.7),
        (4, 6, 70, 30, 40, 85),
    ],
)
def test_score_logic(isolated_app, visible_passed, hidden_passed, result_score, result_visible, result_hidden, subtotal):
    total_passed = visible_passed + hidden_passed
    events = [
        {"id": 1, "type": "tests_ran", "detail": {"passed": 3, "total": 10}},
        {"id": 2, "type": "code_edited", "detail": {}},
        {"id": 3, "type": "agent_prompt", "detail": {"mode": "live"}},
        {"id": 4, "type": "agent_reply", "detail": {"mode": "live"}},
        {"id": 5, "type": "tests_ran", "detail": {"passed": total_passed, "total": 10}},
    ]
    result = {
        "passed": total_passed, "total": 10,
        "visible_passed": visible_passed, "visible_total": 4,
        "hidden_passed": hidden_passed, "hidden_total": 6,
    }
    score = isolated_app.score_session(
        events, result, "this note explains the root cause", {"checklist": ["a", "b"]},
    )
    assert score["result"] == result_score
    assert score["result_visible"] == result_visible
    assert score["result_hidden"] == result_hidden
    assert "process" not in score
    assert score["agent"] == 15
    assert score["quality"] is None
    assert score["auto_subtotal"] == subtotal
    assert score["max_auto"] == 85
    assert score["framework_auto_max"] == 85
    assert score["checklist"] == ["a", "b"]


def test_no_process_points_or_redistribution(isolated_app):
    score = isolated_app.score_session
    public = dict(total=4, passed=3, visible_total=4, visible_passed=3)
    events = [{"type": "tests_ran", "id": 1, "detail": public},
              {"type": "code_edited", "id": 2, "detail": {}},
              {"type": "tests_ran", "id": 3, "detail": public}]
    partial = score(events, public, "长篇作答笔记" * 15, {})
    assert partial["result_hidden"] is None
    assert partial["auto_subtotal"] == 22.5
    assert partial["max_auto"] == 30
    assert score([], {"status": "timeout"}, "", {})["result"] == 0
    assert score([], {"status": "runner_error"}, "", {})["result"] is None
    both = dict(public, hidden_total=8, hidden_passed=6, passed=9, total=12)
    assert score([], both, "", {})["result"] == 52.5


def test_score_result_marks_stale_final_code_as_untested(isolated_app):
    events = [
        {"id": 1, "type": "tests_ran", "detail": {"passed": 10, "total": 10}},
        {"id": 2, "type": "code_edited", "detail": {}},
    ]
    result = {
        "passed": 10, "total": 10,
        "visible_passed": 4, "visible_total": 4,
        "hidden_passed": 6, "hidden_total": 6,
    }
    score = isolated_app.score_session(events, result, "", {"checklist": []})
    assert score["result"] is None
    assert "未运行测试" in score["result_note"]


def test_simulated_agent_does_not_award_ai_score(isolated_app):
    score = isolated_app.score_session(
        [{"id": 1, "type": "agent_prompt", "detail": {"mode": "demo"}},
         {"id": 2, "type": "agent_reply", "detail": {"mode": "demo"}}],
        {"status": "structural", "passed": None, "total": None}, "", {"checklist": []},
    )
    assert score["agent"] is None
    assert score["result"] is None
    assert score["max_auto"] == 0
    assert score["auto_subtotal"] == 0


class FakeRedis:
    """In-memory sorted sets and atomic queue script operations."""

    def __init__(self):
        self.sets = defaultdict(dict)
        self.lock = threading.RLock()

    def ping(self):
        return True

    def zadd(self, key, members):
        with self.lock:
            self.sets[key].update(members)

    def zrem(self, key, member):
        with self.lock:
            self.sets[key].pop(member, None)

    def zrank(self, key, member):
        with self.lock:
            members = self.sets[key]
            if member not in members:
                return None
            return sorted(members, key=lambda item: (members[item], item)).index(member)

    def zcard(self, key):
        with self.lock:
            return len(self.sets[key])

    def zscore(self, key, member):
        with self.lock:
            return self.sets[key].get(member)

    def zremrangebyscore(self, key, minimum, maximum):
        with self.lock:
            for member, score in list(self.sets[key].items()):
                if minimum <= score <= maximum:
                    self.zrem(key, member)

    def eval(self, script, key_count, waiting, active, sid, *args):
        assert key_count == 2
        with self.lock:
            if "ZREMRANGEBYSCORE" in script:
                expiry, capacity, timestamp = args
                self.zremrangebyscore(active, float("-inf"), expiry)
                rank = self.zrank(waiting, sid)
                if rank is None or rank >= capacity or self.zcard(active) >= capacity:
                    return 0
                self.zrem(waiting, sid)
                self.zadd(active, {sid: timestamp})
                return 1
            assert "ZSCORE" in script
            score, capacity = args
            if any(self.zscore(key, sid) is not None for key in (waiting, active)):
                return -1
            if self.zcard(waiting) >= capacity:
                return -2
            self.zadd(waiting, {sid: score})
            return 1


@pytest.fixture(params=["memory", "redis"])
def queue_factory(request, isolated_app, monkeypatch):
    if request.param == "memory":
        return isolated_app.DockerTestQueue
    monkeypatch.setattr(redis.Redis, "from_url", lambda *args, **kwargs: FakeRedis())

    def create(**limits):
        return isolated_app.RedisTestQueue("redis://unused", **limits)

    return create


def wait_for_queue_position(queue, sid, position):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        state = queue.status(sid)
        if state["state"] == "queued" and state["position"] == position:
            return state
        time.sleep(0.01)
    pytest.fail(f"{sid} did not reach position {position}: {queue.status(sid)}")


def test_queue_fifo_capacity_and_duplicate_sessions(queue_factory):
    queue = queue_factory(max_concurrent=1, max_queued=2, wait_timeout=4)
    assert queue.status("first")["state"] == "idle"
    queue.acquire("first")
    assert queue.status("first")["state"] == "running"
    with pytest.raises(HTTPException) as duplicate:
        queue.acquire("first")
    assert duplicate.value.status_code == 409

    with ThreadPoolExecutor(max_workers=2) as pool:
        second = pool.submit(queue.acquire, "second")
        state = wait_for_queue_position(queue, "second", 1)
        assert state["active"] == 1
        third = pool.submit(queue.acquire, "third")
        assert wait_for_queue_position(queue, "third", 2)["queued"] == 2
        with pytest.raises(HTTPException) as duplicate:
            queue.acquire("third")
        assert duplicate.value.status_code == 409
        with pytest.raises(HTTPException) as full:
            queue.acquire("overflow")
        assert full.value.status_code == 429

        queue.release("first")
        assert second.result(timeout=2) >= 0
        assert queue.status("second")["state"] == "running"
        assert queue.status("first")["state"] == "idle"
        wait_for_queue_position(queue, "third", 1)
        assert not third.done()
        queue.release("second")
        assert third.result(timeout=2) >= 0
        queue.release("third")
        assert queue.status("third")["state"] == "idle"


def test_queue_timeout_clears_waiting_slot(queue_factory):
    queue = queue_factory(max_concurrent=1, max_queued=1, wait_timeout=0.25)
    queue.acquire("running")
    with pytest.raises(HTTPException) as timeout:
        queue.acquire("waiting")
    assert timeout.value.status_code == 504
    assert queue.status("waiting")["state"] == "idle"
    assert queue.status("waiting")["queued"] == 0
    queue.release("running")
    queue.acquire("waiting")
    assert queue.status("waiting")["active"] == 1
    queue.release("waiting")


def test_redis_promotion_reclaims_expired_active_slots(isolated_app, monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(redis.Redis, "from_url", lambda *args, **kwargs: fake)
    queue = isolated_app.RedisTestQueue("redis://unused", max_concurrent=1, max_queued=1, wait_timeout=1)
    fake.zadd(queue.active, {"expired": time.time() - 61})
    queue.acquire("next")
    assert queue.status("expired")["state"] == "idle"
    assert queue.status("next")["active"] == 1
    queue.release("next")


def test_public_tasks_exclude_hidden_tests():
    for task in TASKS:
        assert "hidden_tests" in task
        assert "hidden_tests" not in public_task(task)
        assert public_task(task)["id"] == task["id"]


@pytest.mark.parametrize("role", ROLE_TYPE_PREF)
def test_recommendations_only_include_public_tasks_from_requested_role(role):
    recommendations = recommend_tasks(role)
    assert recommendations
    assert all(item["task"]["role"] == role for item in recommendations)
    assert all("hidden_tests" not in item["task"] for item in recommendations)
    scores = [item["score"] for item in recommendations]
    assert scores == sorted(scores, reverse=True)
    assert min(scores) >= 10


def test_llm_settings_defaults_and_mode(isolated_app, monkeypatch):
    assert isolated_app.llm_settings() == {
        "api_key": "",
        "model": "qwen-flash",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    }
    assert isolated_app.agent_mode() == "demo"
    monkeypatch.setenv("LLM_API_KEY", "  ")
    assert isolated_app.agent_mode() == "demo"
    monkeypatch.setenv("LLM_API_KEY", "  fake-key  ")
    monkeypatch.setenv("LLM_MODEL", "  ")
    monkeypatch.setenv("LLM_BASE_URL", " https://llm.invalid/v1/ ")
    assert isolated_app.agent_mode() == "live"
    assert isolated_app.llm_settings() == {
        "api_key": "fake-key", "model": "qwen-flash", "base_url": "https://llm.invalid/v1",
    }


def test_llm_provider_errors_redact_response_and_key(isolated_app, monkeypatch):
    secret = "fake-provider-key"
    monkeypatch.setenv("LLM_API_KEY", secret)
    client = httpx.AsyncClient

    def reject(request):
        assert request.headers["authorization"] == f"Bearer {secret}"
        return httpx.Response(401, text=f"provider diagnostic: {secret}")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs:
                        client(transport=httpx.MockTransport(reject), **{**kwargs, "trust_env": False}))
    with pytest.raises(HTTPException) as error:
        asyncio.run(isolated_app.call_qwen([]))
    assert error.value.status_code == 502
    assert "401" in error.value.detail
    assert secret not in error.value.detail
    assert "provider diagnostic" not in error.value.detail


def test_llm_network_timeout_and_connect_error_redact_key(isolated_app, monkeypatch):
    secret = "fake-timeout-secret"
    monkeypatch.setenv("LLM_API_KEY", secret)
    client = httpx.AsyncClient

    def timeout_handler(request):
        raise httpx.ReadTimeout(f"timed out for {secret}", request=request)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs:
                        client(transport=httpx.MockTransport(timeout_handler), **{**kwargs, "trust_env": False}))
    with pytest.raises(HTTPException) as error:
        asyncio.run(isolated_app.call_qwen([]))
    assert error.value.status_code == 504
    assert secret not in error.value.detail

    def connect_error_handler(request):
        raise httpx.ConnectError(f"failed for {secret}", request=request)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs:
                        client(transport=httpx.MockTransport(connect_error_handler), **{**kwargs, "trust_env": False}))
    with pytest.raises(HTTPException) as conn_error:
        asyncio.run(isolated_app.call_qwen([]))
    assert conn_error.value.status_code == 502
    assert secret not in conn_error.value.detail


def _valid_task_payload(isolated_app, **overrides):
    base = {
        "id": "custom-sample-task",
        "title": "Sample Task",
        "role": "后端工程师",
        "level": "中级",
        "type": "bug-fix",
        "duration_minutes": 45,
        "order": 10,
        "tags": ["python"],
        "description": "Fix the bug.",
        "checklist": ["edge cases"],
        "starter": {"app/main.py": "def solve(x):\n    return x\n"},
        "editable": ["app/main.py"],
        "entry": {"file": "app/main.py", "function": "solve"},
        "hidden_tests": "import unittest\n",
        "runtime": "python",
        "image": isolated_app.PYTHON_RUNNER_IMAGE,
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(("overrides", "expected_id"), [
    ({"id": "Invalid_ID"}, None),
    ({"id": "other-task-id"}, "custom-sample-task"),
    ({"title": "   "}, None),
    ({"type": "unknown-type"}, None),
    ({"duration_minutes": 2}, None),
    ({"order": True}, None),
    ({"tags": [123]}, None),
    ({"starter": {}}, None),
    ({"starter": {"../escape.py": "x"}}, None),
    ({"editable": ["missing.py"]}, None),
    ({"entry": {"file": "app/main.py", "function": "1bad"}}, None),
    ({"hidden_tests": ""}, None),
    ({"runtime": "rust"}, None),
    ({"image": "evil/image:latest"}, None),
    ({"test_command": ["rm", "-rf", "/"]}, None),
    ({"hidden_test_path": "app/main.py"}, None),
])
def test_validate_task_definition_rejects_invalid_payloads(isolated_app, overrides, expected_id):
    payload = _valid_task_payload(isolated_app, **overrides)
    with pytest.raises(HTTPException) as error:
        isolated_app.validate_task_definition(payload, expected_id=expected_id)
    assert error.value.status_code == 422


def test_validate_task_definition_supports_and_validates_cpp_runtime(isolated_app):
    valid_cpp = _valid_task_payload(
        isolated_app,
        id="custom-cpp-task",
        starter={"src/sol.cpp": "int solve() { return 0; }\n"},
        editable=["src/sol.cpp"],
        entry={"file": "src/sol.cpp", "function": "solve"},
        runtime="cpp",
        image=isolated_app.GCC_RUNNER_IMAGE,
        test_command=["sh", "-c", "g++ src/sol.cpp -o /tmp/a && /tmp/a"],
        hidden_test_command=["sh", "-c", "g++ tests/hidden.cpp -o /tmp/b && /tmp/b"],
        test_count_per_suite=3,
    )
    validated = isolated_app.validate_task_definition(valid_cpp)
    assert validated["runtime"] == "cpp"
    assert validated["hidden_test_path"] == "tests/hidden.cpp"

    bad_cmd = {**valid_cpp, "test_command": ["bash", "-c", "true"]}
    with pytest.raises(HTTPException) as err1:
        isolated_app.validate_task_definition(bad_cmd)
    assert err1.value.status_code == 422

    bad_count = {**valid_cpp, "test_count_per_suite": 0}
    with pytest.raises(HTTPException) as err2:
        isolated_app.validate_task_definition(bad_count)
    assert err2.value.status_code == 422


def test_setup_db_migrates_legacy_exam_code_index_and_preserves_data(isolated_app, tmp_path, monkeypatch):
    database = tmp_path / "legacy.db"
    monkeypatch.setattr(isolated_app, "DB_PATH", database)
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.executescript("""
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY, task_id TEXT NOT NULL, created_at TEXT NOT NULL,
                status TEXT NOT NULL, files TEXT NOT NULL, notes TEXT NOT NULL,
                last_result TEXT, submission TEXT, exam_code TEXT
            );
            CREATE UNIQUE INDEX idx_sessions_exam_code ON sessions(exam_code);
            INSERT INTO sessions VALUES ('legacy', 'task', 'date', 'waiting', '{}', 'notes', NULL, NULL, 'CODE');
        """)

    isolated_app.setup_db()
    isolated_app.setup_db()
    with closing(isolated_app.db()) as conn, conn:
        row = conn.execute("SELECT * FROM sessions WHERE id='legacy'").fetchone()
        assert (row["exam_code"], row["notes"], row["revision"], row["max_attempts"]) == ("CODE", "notes", 0, 1)
        conn.execute("""
            INSERT INTO sessions (id, task_id, created_at, status, files, notes, exam_code)
            VALUES ('new', 'task', 'date', 'active', '{}', '', 'CODE')
        """)
        assert conn.execute("SELECT COUNT(*) FROM sessions WHERE exam_code='CODE'").fetchone()[0] == 2
