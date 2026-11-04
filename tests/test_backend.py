import os
from pathlib import Path
import tempfile

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = str(Path(TEMP_DIR.name) / "test.db")

from fastapi.testclient import TestClient  # noqa: E402
from app import app, isolated_tests, structural_check, score_session  # noqa: E402

client = TestClient(app)


def test_lifecycle_and_events():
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
    assert submitted["submission"]["score"]["quality"] is None
    assert len(submitted["events"]) >= 6
    assert client.put(f"/api/sessions/{sid}/notes", json={"text": "x"}).status_code == 409


def test_examiner_lists_named_sessions_and_reads_live_state():
    created = client.post("/api/sessions", json={"candidate_name": "张同学"})
    assert created.status_code == 200
    sid = created.json()["id"]
    assert created.json()["candidate_name"] == "张同学"
    assert client.put(f"/api/sessions/{sid}/notes", json={"text": "正在分析边界条件"}).status_code == 200
    sessions = client.get("/api/sessions").json()
    summary = next(item for item in sessions if item["id"] == sid)
    assert summary["candidate_name"] == "张同学"
    assert summary["status"] == "active"
    assert summary["event_count"] >= 2
    assert client.get(f"/api/sessions/{sid}").json()["notes"] == "正在分析边界条件"


def test_examiner_creates_configured_exam_and_candidates_join():
    created = client.post("/api/exams", json={
        "task_id": "backend-decimal-fix", "duration_minutes": 45, "ai_limit": 0,
    })
    assert created.status_code == 200
    exam = created.json()
    assert exam["status"] == "waiting"
    assert exam["duration_minutes"] == 45
    assert exam["ai_limit"] == 0
    assert len(exam["exam_code"]) == 6
    joined = client.post("/api/exams/join", json={
        "exam_code": exam["exam_code"].lower(), "candidate_name": "李同学",
    })
    assert joined.status_code == 200
    assert joined.json()["status"] == "active"
    assert joined.json()["candidate_name"] == "李同学"
    # 考试码可复用：第二位候选人加入同一场考试，得到独立 session（多人隔离）
    joined2 = client.post("/api/exams/join", json={
        "exam_code": exam["exam_code"], "candidate_name": "另一位",
    })
    assert joined2.status_code == 200
    assert joined2.json()["id"] != joined.json()["id"]
    assert joined2.json()["candidate_name"] == "另一位"
    # ai_limit=0：候选人调用 AI 会被拒绝
    limited = client.post(f"/api/sessions/{joined.json()['id']}/agent", json={"prompt": "请提示一下"})
    assert limited.status_code == 429


def test_create_exam_unknown_task_rejected():
    assert client.post("/api/exams", json={"task_id": "no-such-task"}).status_code == 404


def test_syntax_check_never_executes_code():
    assert structural_check("def calculate_total(\n", "calculate_total")["status"] == "syntax_error"
    assert structural_check("print('hi')", "calculate_total")["status"] == "structural"
    # 入口函数/类名可配置，支持类入口（如 LRUCache）
    assert structural_check("class LRUCache:\n    pass\n", "LRUCache")["status"] == "structural"
    assert structural_check("def two_sum(a, b):\n    pass\n", "calculate_total")["status"] == "structural"


def test_score_logic():
    events = [
        {"id": 1, "type": "tests_ran", "detail": {"total": 10}},
        {"id": 2, "type": "code_edited", "detail": {}},
        {"id": 3, "type": "agent_prompt", "detail": {"mode": "live"}},
        {"id": 4, "type": "agent_reply", "detail": {"mode": "live"}},
        {"id": 5, "type": "tests_ran", "detail": {"total": 10}},
    ]
    score = score_session(events, {"passed": 8, "total": 10}, "this note is long enough and explains the root cause")
    assert score["result"] == 32
    assert score["process"] == 30
    assert score["agent"] == 20
    assert score["auto_subtotal"] == 82
    assert score["max_auto"] == 90


def test_simulated_agent_does_not_award_ai_score():
    score = score_session(
        [{"id":1,"type":"agent_prompt","detail":{"mode":"demo"}},
         {"id":2,"type":"agent_reply","detail":{"mode":"demo"}}],
        {"status":"structural", "passed":None, "total":None}, "")
    assert score["agent"] is None
    assert score["result"] is None
    assert score["max_auto"] == 30


def test_qwen_live_api_mocked_and_key_is_not_exposed(monkeypatch):
    """Runs a fake HTTP transport; no paid or live API request is made."""
    import json
    import httpx
    import app as server

    monkeypatch.setenv("LLM_API_KEY", "sk-test-secret-never-publish")
    monkeypatch.setenv("LLM_MODEL", "qwen-flash")
    monkeypatch.setenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    seen = []

    def handler(request):
        assert str(request.url) == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer sk-test-secret-never-publish"
        data = json.loads(request.content)
        assert data["model"] == "qwen-flash"
        assert data["messages"]
        seen.append(data)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "我建议先验证 Decimal 的边界条件。"}}],
            "usage": {"prompt_tokens": 77, "completion_tokens": 18, "total_tokens": 95},
        })

    original_async_client = httpx.AsyncClient
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda *a, **kw: original_async_client(*a, transport=httpx.MockTransport(handler), **kw))
    sid = client.post("/api/sessions").json()["id"]
    status = client.get(f"/api/sessions/{sid}").json()
    assert status["agent_mode"] == "live"
    assert status["agent_model"] == "qwen-flash"
    assert "sk-test-secret-never-publish" not in json.dumps(status)
    response = client.post(f"/api/sessions/{sid}/agent", json={"prompt": "为什么浮点数会有问题？"})
    assert response.status_code == 200
    assert response.json()["answer"].startswith("我建议")
    assert response.json()["model"] == "qwen-flash"
    assert response.json()["usage"]["total_tokens"] == 95
    check = client.post("/api/llm/check")
    assert check.status_code == 200
    assert check.json()["ok"] is True
    assert len(seen) == 2
    assert seen[0]["messages"][1]["content"].find("题目要求") >= 0
    assert seen[1]["max_tokens"] == 24
    assert "sk-test-secret-never-publish" not in (json.dumps(response.json()) + json.dumps(check.json()))


def test_qwen_401_reports_guidance_without_key(monkeypatch):
    import httpx
    import app as server
    monkeypatch.setenv("LLM_API_KEY", "sk-test-secret-never-publish")
    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda *a, **kw: real_async_client(*a,
        transport=httpx.MockTransport(lambda req: httpx.Response(401, text="SECRET sk-test-secret-never-publish")), **kw))
    response = client.post('/api/llm/check')
    assert response.status_code == 502
    assert '401' in response.json()['detail']
    assert '地域' in response.json()['detail']
    assert 'sk-test-' not in response.text


def test_unconfigured_connection_check_is_explicit(monkeypatch):
    monkeypatch.delenv('LLM_API_KEY', raising=False)
    r=client.post('/api/llm/check')
    assert r.status_code == 400
    assert '.env' in r.json()['detail']


def test_tasks_endpoint_returns_multiple_and_no_hidden_tests():
    tasks = client.get("/api/tasks").json()
    assert len(tasks) == 9
    assert {t["role"] for t in tasks} == {"前端工程师", "后端工程师", "LLM 工程师", "Research Scientist"}
    for t in tasks:
        assert "hidden_tests" not in t
        assert t.get("id")
        assert t.get("title")
        assert t.get("type") in ("bug-fix", "feature", "algorithm")


def test_tasks_filter_by_role():
    backend = client.get("/api/tasks", params={"role": "后端工程师"}).json()
    assert backend
    assert all(t["role"] == "后端工程师" for t in backend)


def test_recommendation_strictly_filters_each_role():
    for role in ("前端工程师", "后端工程师", "LLM 工程师", "Research Scientist"):
        recs = client.get("/api/tasks/recommend", params={"role": role}).json()
        assert recs
        assert all(r["task"]["role"] == role for r in recs)
        assert all(r["score"] >= 10 for r in recs)
        assert all("hidden_tests" not in r["task"] for r in recs)


def test_frontend_tasks_declare_node_isolation_runtime():
    tasks = client.get("/api/tasks", params={"role": "前端工程师"}).json()
    assert len(tasks) == 2
    assert all(t["runtime"] == "node" for t in tasks)
    assert all(t["image"] == "node:22-slim" for t in tasks)
    assert structural_check("export function todoReducer() {}", "todoReducer", "node")["status"] == "structural"
