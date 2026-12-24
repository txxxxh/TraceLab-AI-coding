"""Exam control, LLM transport, task, and runner endpoint flows."""

from __future__ import annotations

import json
from pathlib import Path
import uuid

import httpx


def test_examiner_creates_configured_exam_and_candidates_join(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    display_name = candidate_client["account"]["display_name"]
    created = examiner.post("/api/exams", json={
        "task_id": "backend-config-parse", "duration_minutes": 45, "ai_limit": 0, "max_attempts": 2,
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
        "task_id": "backend-config-parse", "candidate_user_ids": [client.get('/api/auth/me').json()['id']],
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
    assert set(expired) == {"status", "score", "final"}
    expired = examiner.get(f"/api/sessions/{sid}").json()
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
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda *a, **kw: original_async_client(*a, transport=httpx.MockTransport(handler), **{**kw, "trust_env": False}))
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
        transport=httpx.MockTransport(lambda req: httpx.Response(401, text="SECRET sk-test-secret-never-publish")), **{**kw, "trust_env": False}))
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
    assert len(tasks) >= 11 and all(t["level"] != "初级" for t in tasks)
    assert {t["role"] for t in tasks} == {"前端工程师", "后端工程师", "LLM 工程师", "Research Scientist", "AI 产品经理"}
    for t in tasks:
        assert "hidden_tests" not in t
        assert t.get("id")
        assert not {"title", "starter", "description", "editable"}.intersection(t)
        assert t.get("type") in ("bug-fix", "feature", "algorithm")


def test_product_review_uses_submitted_rubric(candidate_client, examiner_client):
    examiner = examiner_client["client"]
    student = candidate_client["client"]
    exam = examiner.post("/api/exams", json={"task_id": "ai-pm-eval-release"}).json()
    attempt = student.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()
    url = "/api/sessions/" + attempt["id"]
    result = student.post(url + "/submit").json()
    assert examiner.post(url + "/grade", json={"quality": 16}).status_code == 422
    graded = examiner.post(url + "/grade", json={"quality": 15})
    assert graded.status_code == 200
    assert student.get(url).json() == {"status": "submitted", "final": True, "score": result["score"] + 15}


def test_prior_product_rubric_still_applies(candidate_client, examiner_client, isolated_app, monkeypatch):
    # Simulate an exam submitted and signed before the new scoring framework.
    with monkeypatch.context() as old:
        old.setattr(isolated_app, "score_session", lambda *args: {
            "auto_subtotal": 42, "category_max": {"quality": 50}, "quality": None,
        })
        client = candidate_client["client"]
        sid = client.post("/api/sessions").json()["id"]
        url = "/api/sessions/" + sid
        assert client.post(url + "/submit").status_code == 200
    graded = examiner_client["client"].post(url + "/grade", json={"quality": 47})
    assert graded.status_code == 200
    assert graded.json()["submission_integrity"]
    assert client.get(url).json()["score"] == 89


def test_no_credit_for_previous_revision(candidate_client, isolated_app):
    sid = candidate_client["client"].post("/api/sessions").json()["id"]
    previous = {"revision": 0, "total": 2, "passed": 2, "visible_total": 1, "visible_passed": 1,
                "hidden_total": 1, "hidden_passed": 1}
    with isolated_app.db() as conn:
        conn.execute("UPDATE sessions SET revision=1,last_result=? WHERE id=?", (json.dumps(previous), sid))
    isolated_app.finalize_submission(sid)
    assert isolated_app.session_view(sid)["submission"]["score"]["result"] is None


def test_manual_grade_flow_and_integrity(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    created = client.post("/api/sessions").json()
    sid = created["id"]
    client.post(f"/api/sessions/{sid}/submit")
    before = examiner.get(f"/api/sessions/{sid}").json()
    assert before["submission"]["score"]["quality"] is None
    graded = examiner.post(f"/api/sessions/{sid}/grade", json={"quality": 12, "comment": "边界处理完整"})
    assert graded.status_code == 200
    score = graded.json()["submission"]["score"]
    assert score["quality"] == 12
    assert score["quality_comment"] == "边界处理完整"
    assert score["total"] == round(score["auto_subtotal"] + 12, 1)
    assert graded.json()["manual_grade_integrity"] is True
    assert examiner.post(f"/api/sessions/{sid}/grade", json={"quality": 16, "comment": ""}).status_code == 422


def test_examiner_can_version_and_archive_question_bank_tasks(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    assert examiner.get("/question-bank").status_code == 200
    assert client.get("/question-bank").status_code == 403
    assert client.get("/api/admin/tasks").status_code == 403

    source = next(
        task for task in examiner.get("/api/admin/tasks").json()
        if task["id"] == "backend-config-parse"
    )
    definition = {key: value for key, value in source.items() if key != "active"}
    definition["id"] = f"test-versioned-task-{uuid.uuid4().hex[:8]}"
    definition["title"] = "Version one"
    created = examiner.post("/api/admin/tasks", json=definition)
    assert created.status_code == 200
    assert created.json()["version"] == 1

    first_exam = examiner.post("/api/exams", json={
        "task_id": definition["id"], "task_version": 1, "max_attempts": 2,
    }).json()
    updated = {**definition, "title": "Version two"}
    updated["hidden_tests"] = definition["hidden_tests"] + "\n# version two"
    saved = examiner.put(f"/api/admin/tasks/{definition['id']}", json=updated)
    assert saved.status_code == 200
    assert saved.json()["version"] == 2
    assert examiner.put(f"/api/admin/tasks/{definition['id']}", json=updated).status_code == 409

    old_exam = examiner.get(f"/api/sessions/{first_exam['id']}").json()
    assert old_exam["task"]["title"] == "Version one"
    assert old_exam["task_version"] == 1
    joined = client.post("/api/exams/join", json={"exam_code": first_exam["exam_code"]})
    assert joined.status_code == 200
    assert joined.json()["task"]["title"] == "Version one"
    assert joined.json()["task_version"] == 1

    current = next(
        task for task in client.get("/api/tasks").json()
        if task["id"] == definition["id"]
    )
    assert "title" not in current
    assert next(t for t in examiner.get("/api/tasks").json() if t["id"] == definition["id"])["title"] == "Version two"
    assert current["version"] == 2
    assert "hidden_tests" not in current

    archived = examiner.post(f"/api/admin/tasks/{definition['id']}/archive")
    assert archived.status_code == 200
    assert definition["id"] not in {task["id"] for task in client.get("/api/tasks").json()}
    assert client.get(f"/api/sessions/{joined.json()['id']}").json()["task"]["title"] == "Version one"
    assert examiner.post("/api/exams", json={"task_id": definition["id"]}).status_code == 404


def test_tasks_filter_by_role(candidate_client):
    client = candidate_client["client"]
    backend = client.get("/api/tasks", params={"role": "后端工程师"}).json()
    assert backend
    assert all(t["role"] == "后端工程师" for t in backend)


def test_recommendation_strictly_filters_each_role(examiner_client):
    examiner = examiner_client["client"]
    for role in ("前端工程师", "后端工程师", "LLM 工程师", "Research Scientist", "AI 产品经理"):
        recs = examiner.get("/api/tasks/recommend", params={"role": role}).json()
        assert recs
        assert all(r["task"]["role"] == role for r in recs)
        assert all(r["score"] >= 10 for r in recs)
        assert all("hidden_tests" not in r["task"] for r in recs)


def test_frontend_tasks_declare_node_isolation_runtime(candidate_client, isolated_app):
    client = candidate_client["client"]
    tasks = client.get("/api/tasks", params={"role": "前端工程师"}).json()
    assert {"frontend-pagination", "frontend-deep-clone", "course-seat-plan", "course-seat-holds",
            "course-cinema-ledger"} <= {t["id"] for t in tasks}
    assert all(t["runtime"] == "node" for t in tasks)
    assert all(t["image"] == "node:22-slim" for t in tasks)
    assert isolated_app.structural_check("export function todoReducer() {}", "todoReducer", "node")["status"] == "structural"


def test_python_runner_preinstalls_numpy(isolated_app):
    runner = Path(__file__).parents[2] / "runners" / "python"
    content = (runner / "Dockerfile").read_text(encoding="utf-8")
    dependencies = (runner / "requirements.txt").read_text(encoding="utf-8")
    assert isolated_app.PYTHON_RUNNER_IMAGE == "tracelab-python-runner:3.12-v1"
    assert "runner-requirements.txt" in content
    assert "numpy==" in dependencies


def test_c_and_cpp_tasks_use_isolated_gcc_runner(candidate_client, isolated_app):
    client = candidate_client["client"]
    tasks = {t["id"]: isolated_app.public_task(t) for t in isolated_app.task_catalog(mock=True)}
    c_task = tasks["backend-c-sum"]
    cpp_task = tasks["backend-cpp-unique"]
    assert c_task["runtime"] == "c" and c_task["entry"]["file"].endswith(".c")
    assert cpp_task["runtime"] == "cpp" and cpp_task["entry"]["file"].endswith(".cpp")
    assert c_task["image"] == cpp_task["image"] == isolated_app.GCC_RUNNER_IMAGE
    assert "hidden_tests" not in c_task and "hidden_tests" not in cpp_task
    dockerfile = Path(__file__).parents[2] / "runners" / "gcc" / "Dockerfile"
    assert "gcc:14" in dockerfile.read_text(encoding="utf-8")


def test_examiner_candidates_list_and_test_queue_status(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner = examiner_client["client"]
    session = client.post("/api/sessions").json()
    sid = session["id"]

    queue_state = client.get(f"/api/sessions/{sid}/test-queue")
    assert queue_state.status_code == 200
    assert queue_state.json()["state"] == "idle"

    assert client.get("/api/candidates").status_code == 403
    candidates = examiner.get("/api/candidates")
    assert candidates.status_code == 200
    record = next(item for item in candidates.json() if item["username"] == candidate_client["account"]["username"])
    assert record["attended"] is True
    assert record["exam_count"] >= 1


def test_exam_window_validation_assignment_and_control_actions(
    candidate_client, second_candidate_client, examiner_client,
):
    client = candidate_client["client"]
    other = second_candidate_client["client"]
    examiner = examiner_client["client"]

    # 结束时间早于开始时间 & 无效考生 ID
    assert examiner.post("/api/exams", json={
        "task_id": "backend-config-parse",
        "valid_from": "2030-05-02T00:00:00+00:00",
        "valid_until": "2030-05-01T00:00:00+00:00",
    }).status_code == 422
    assert examiner.post("/api/exams", json={
        "task_id": "backend-config-parse",
        "candidate_user_ids": ["nonexistent-user-id"],
    }).status_code == 422

    # 未开始窗口 -> 403
    future_exam = examiner.post("/api/exams", json={
        "task_id": "backend-config-parse",
        "valid_from": "2099-01-01T00:00:00+00:00",
    }).json()
    assert client.get(f"/api/exams/{future_exam['exam_code']}/preview").status_code == 403
    assert client.post("/api/exams/join", json={"exam_code": future_exam["exam_code"]}).status_code == 403

    # 已过期窗口 -> 410
    expired_exam = examiner.post("/api/exams", json={
        "task_id": "backend-config-parse",
        "valid_until": "2020-01-01T00:00:00+00:00",
    }).json()
    assert client.get(f"/api/exams/{expired_exam['exam_code']}/preview").status_code == 410
    assert client.post("/api/exams/join", json={"exam_code": expired_exam["exam_code"]}).status_code == 410

    # 撤销考试码 -> 410
    revokable = examiner.post("/api/exams", json={"task_id": "backend-config-parse"}).json()
    assert examiner.post(f"/api/exams/{revokable['id']}/control", json={"action": "revoke"}).status_code == 200
    assert client.get(f"/api/exams/{revokable['exam_code']}/preview").status_code == 410
    assert client.post("/api/exams/join", json={"exam_code": revokable["exam_code"]}).status_code == 410

    # 指定考生隔离 + 延时 + 强制交卷 + 未提交不可评分
    me_id = client.get("/api/auth/me").json()["id"]
    assigned = examiner.post("/api/exams", json={
        "task_id": "backend-config-parse", "candidate_user_ids": [me_id], "duration_minutes": 30,
    }).json()
    assert other.get(f"/api/exams/{assigned['exam_code']}/preview").status_code == 403
    assert other.post("/api/exams/join", json={"exam_code": assigned["exam_code"]}).status_code == 403

    joined = client.post("/api/exams/join", json={"exam_code": assigned["exam_code"]}).json()
    sid = joined["id"]
    assert examiner.post(f"/api/sessions/{sid}/grade", json={"quality": 10, "comment": "early"}).status_code == 409

    extended_active = examiner.post(f"/api/exams/{sid}/control", json={"action": "extend", "minutes": 10})
    assert extended_active.status_code == 200
    assert examiner.post(f"/api/exams/{sid}/control", json={"action": "pause"}).status_code == 200
    extended_paused = examiner.post(f"/api/exams/{sid}/control", json={"action": "extend", "minutes": 5})
    assert extended_paused.status_code == 200
    ended = examiner.post(f"/api/exams/{sid}/control", json={"action": "end"})
    assert ended.status_code == 200
    assert ended.json()["status"] == "submitted"
    assert ended.json()["submission"]["reason"] == "examiner_ended"
