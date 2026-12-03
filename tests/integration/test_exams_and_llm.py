"""Exam control, LLM transport, task, and runner endpoint flows."""

from __future__ import annotations

import json

import httpx


def test_examiner_creates_configured_exam_and_candidates_join(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    display_name = candidate_client["account"]["display_name"]
    created = examiner.post("/api/exams", json={
        "task_id": "backend-decimal-fix", "duration_minutes": 45, "ai_limit": 0, "max_attempts": 2,
    })
    assert created.status_code == 200
    exam = created.json()
    assert exam["status"] == "waiting"
    assert exam["duration_minutes"] == 45
    assert exam["ai_limit"] == 0
    assert len(exam["exam_code"]) == 8
    preview = client.get(f"/api/exams/{exam['exam_code'].lower()}/preview")
    assert preview.status_code == 200
    assert preview.json()["task"]["role"] == "后端工程师"
    assert preview.json()["pending_count"] == 1
    assert "hidden_tests" not in preview.json()["task"]
    joined = client.post("/api/exams/join", json={
        "exam_code": exam["exam_code"].lower(), "candidate_name": "李同学",
    })
    assert joined.status_code == 200
    assert joined.json()["status"] == "active"
    assert joined.json()["candidate_name"] == display_name
    # 考试码可复用：第二位候选人加入同一场考试，得到独立 session（多人隔离）
    joined2 = client.post("/api/exams/join", json={
        "exam_code": exam["exam_code"], "candidate_name": "另一位",
    })
    assert joined2.status_code == 200
    assert joined2.json()["id"] != joined.json()["id"]
    assert joined2.json()["candidate_name"] == display_name
    # ai_limit=0：候选人调用 AI 会被拒绝
    limited = client.post(f"/api/sessions/{joined.json()['id']}/agent", json={"prompt": "请提示一下"})
    assert limited.status_code == 429


def test_create_exam_unknown_task_rejected(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    assert examiner.post("/api/exams", json={"task_id": "no-such-task"}).status_code == 404
    assert client.get("/api/exams/NO-SUCH/preview").status_code == 404


def test_p0_attempt_limit_assignment_controls_and_server_auto_submit(candidate_client, examiner_client, isolated_app):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    assigned = examiner.post("/api/exams", json={
        "task_id": "backend-decimal-fix", "candidate_user_ids": [client.get('/api/auth/me').json()['id']],
        "duration_minutes": 30, "max_attempts": 1,
    }).json()
    joined = client.post("/api/exams/join", json={"exam_code": assigned["exam_code"]})
    assert joined.status_code == 200
    assert client.post("/api/exams/join", json={"exam_code": assigned["exam_code"]}).status_code == 409
    sid = joined.json()["id"]
    paused = examiner.post(f"/api/exams/{sid}/control", json={"action": "pause"})
    assert paused.status_code == 200 and paused.json()["status"] == "paused"
    assert client.put(f"/api/sessions/{sid}/notes", json={"text": "paused"}).status_code == 409
    resumed = examiner.post(f"/api/exams/{sid}/control", json={"action": "resume"})
    assert resumed.status_code == 200 and resumed.json()["status"] == "active"
    with isolated_app.db() as conn:
        conn.execute("UPDATE sessions SET deadline_at='2000-01-01T00:00:00+00:00' WHERE id=?", (sid,))
    expired = client.get(f"/api/sessions/{sid}").json()
    assert expired["status"] == "submitted"
    assert expired["auto_submitted"] is True
    assert expired["submission"]["reason"] == "time_expired"


def test_qwen_live_api_mocked_and_key_is_not_exposed(monkeypatch, candidate_client, isolated_app):
    client = candidate_client["client"]
    server = isolated_app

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


def test_qwen_401_reports_guidance_without_key(monkeypatch, candidate_client, isolated_app):
    client = candidate_client["client"]
    server = isolated_app
    monkeypatch.setenv("LLM_API_KEY", "sk-test-secret-never-publish")
    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda *a, **kw: real_async_client(*a,
        transport=httpx.MockTransport(lambda req: httpx.Response(401, text="SECRET sk-test-secret-never-publish")), **kw))
    response = client.post('/api/llm/check')
    assert response.status_code == 502
    assert '401' in response.json()['detail']
    assert '地域' in response.json()['detail']
    assert 'sk-test-' not in response.text


def test_unconfigured_connection_check_is_explicit(monkeypatch, candidate_client):
    client = candidate_client["client"]
    monkeypatch.delenv('LLM_API_KEY', raising=False)
    r = client.post('/api/llm/check')
    assert r.status_code == 400
    assert '.env' in r.json()['detail']


def test_tasks_endpoint_returns_multiple_and_no_hidden_tests(candidate_client):
    client = candidate_client["client"]
    tasks = client.get("/api/tasks").json()
    assert len(tasks) == 17
    assert {t["role"] for t in tasks} == {"前端工程师", "后端工程师", "LLM 工程师", "Research Scientist"}
    for t in tasks:
        assert "hidden_tests" not in t
        assert t.get("id")
        assert t.get("title")
        assert t.get("type") in ("bug-fix", "feature", "algorithm")


def test_tasks_filter_by_role(candidate_client):
    client = candidate_client["client"]
    backend = client.get("/api/tasks", params={"role": "后端工程师"}).json()
    assert backend
    assert all(t["role"] == "后端工程师" for t in backend)


def test_recommendation_strictly_filters_each_role(examiner_client):
    examiner = examiner_client["client"]
    for role in ("前端工程师", "后端工程师", "LLM 工程师", "Research Scientist"):
        recs = examiner.get("/api/tasks/recommend", params={"role": role}).json()
        assert recs
        assert all(r["task"]["role"] == role for r in recs)
        assert all(r["score"] >= 10 for r in recs)
        assert all("hidden_tests" not in r["task"] for r in recs)


def test_frontend_tasks_declare_node_isolation_runtime(candidate_client, isolated_app):
    client = candidate_client["client"]
    tasks = client.get("/api/tasks", params={"role": "前端工程师"}).json()
    assert len(tasks) == 4
    assert all(t["runtime"] == "node" for t in tasks)
    assert all(t["image"] == "node:22-slim" for t in tasks)
    assert isolated_app.structural_check("export function todoReducer() {}", "todoReducer", "node")["status"] == "structural"


def test_python_runner_preinstalls_numpy(isolated_app):
    from pathlib import Path
    runner = Path(__file__).parents[2] / "runners" / "python"
    content = (runner / "Dockerfile").read_text(encoding="utf-8")
    dependencies = (runner / "requirements.txt").read_text(encoding="utf-8")
    assert isolated_app.PYTHON_RUNNER_IMAGE == "tracelab-python-runner:3.12-v1"
    assert "runner-requirements.txt" in content
    assert "numpy==" in dependencies

