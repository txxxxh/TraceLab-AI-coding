import os
from pathlib import Path
import tempfile
import threading
import time

TEMP_DIR = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = str(Path(TEMP_DIR.name) / "test.db")
os.environ["LLM_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402
from app import app, db, isolated_tests, structural_check, score_session, DockerTestQueue, PYTHON_RUNNER_IMAGE, GCC_RUNNER_IMAGE  # noqa: E402

client = TestClient(app)
examiner_client = TestClient(app)
assert client.post("/api/auth/register", json={
    "username": "candidate", "display_name": "测试考生", "password": "secret88", "role": "candidate",
}).status_code == 200
assert examiner_client.post("/api/auth/register", json={
    "username": "examiner", "display_name": "测试考官", "password": "secret88", "role": "examiner",
}).status_code == 200
client.headers["X-CSRF-Token"] = client.cookies.get("tracelab_csrf")
examiner_client.headers["X-CSRF-Token"] = examiner_client.cookies.get("tracelab_csrf")


def test_auth_errors_and_role_isolation():
    guest = TestClient(app)
    assert guest.post("/api/auth/login", json={"username": "missing", "password": "secret88"}).json()["detail"] == "账号不存在，请先注册"
    wrong = guest.post("/api/auth/login", json={"username": "candidate", "password": "wrong-password"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "用户名或密码错误"
    assert client.get("/examiner", follow_redirects=False).headers["location"] == "/"
    assert client.get("/api/sessions").status_code == 403
    assert examiner_client.post("/api/sessions").status_code == 403


def test_csrf_rejects_authenticated_mutation_without_token():
    unsafe = TestClient(app)
    assert unsafe.post("/api/auth/login", json={"username": "candidate", "password": "secret88"}).status_code == 200
    response = unsafe.put("/api/auth/locale", json={"locale": "en"})
    assert response.status_code == 403
    assert "安全校验" in response.json()["detail"]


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
    assert submitted["audit_integrity"] is True
    assert submitted["submission_integrity"] is True
    assert submitted["submission"]["score"]["quality"] is None
    assert len(submitted["events"]) >= 6
    assert client.put(f"/api/sessions/{sid}/notes", json={"text": "x"}).status_code == 409

def test_harness_api_runs_and_exposes_events():
    sid=client.post('/api/sessions').json()['id']
    response=client.post('/api/harness/runs',json={'session_id':sid,'actions':[{'action':'list_files'},{'action':'finish_task','arguments':{'summary':'verified'}}]})
    assert response.status_code==200; run_id=response.json()['run_id']; deadline=time.time()+3
    while time.time()<deadline:
        state=client.get(f'/api/harness/runs/{run_id}').json()
        if state['status'] in {'completed','failed','aborted','timeout'}: break
        time.sleep(.02)
    assert state['status']=='completed'; assert any(e['type']=='tool_finished' for e in state['events'])


def test_candidate_workspace_can_create_nested_files_and_folders():
    session = client.post("/api/sessions").json()
    sid = session["id"]
    folder = client.post(f"/api/sessions/{sid}/folders", json={"path": "app/utils"})
    assert folder.status_code == 200
    assert folder.json()["directories"] == ["app/utils"]

    created = client.put(f"/api/sessions/{sid}/file", json={
        "path": "app/utils/money.py", "content": "def cents(value):\n    return round(value * 100)\n",
        "revision": folder.json()["revision"],
    })
    assert created.status_code == 200
    assert created.json()["directories"] == ["app/utils"]
    latest = client.get(f"/api/sessions/{sid}").json()
    assert latest["files"]["app/utils/money.py"].startswith("def cents")
    assert "app/utils" in latest["directories"]

    assert client.put(f"/api/sessions/{sid}/file", json={
        "path": "app/../README.md", "content": "bad",
    }).status_code == 422
    assert client.put(f"/api/sessions/{sid}/file", json={
        "path": "README.md", "content": "overwrite",
    }).status_code == 403
    assert client.post(f"/api/sessions/{sid}/folders", json={"path": "tests/escape"}).status_code == 422


def test_isolated_runner_receives_candidate_created_modules(monkeypatch):
    from types import SimpleNamespace
    import app as server

    task = server.get_task("backend-decimal-fix")
    files = dict(task["starter"])
    files["app/pricing.py"] = "def calculate_total(prices, discount_percent=0):\n    return '0.00'\n"
    files["app/helpers/money.py"] = "def cents(value):\n    return round(value * 100)\n"
    seen = {}

    def fake_run(command, **kwargs):
        mount = command[command.index("--mount") + 1]
        workspace = Path(mount.split("src=", 1)[1].split(",dst=", 1)[0])
        seen["helper"] = (workspace / "app/helpers/money.py").read_text(encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="Ran 1 test in 0.001s\n", stderr="")

    monkeypatch.setattr(server.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(server.subprocess, "run", fake_run)
    result = isolated_tests(task, files)
    assert result["status"] == "passed"
    assert seen["helper"].startswith("def cents")


def test_examiner_lists_named_sessions_and_reads_live_state():
    created = client.post("/api/sessions", json={"candidate_name": "张同学"})
    assert created.status_code == 200
    sid = created.json()["id"]
    assert created.json()["candidate_name"] == "测试考生"
    assert client.put(f"/api/sessions/{sid}/notes", json={"text": "正在分析边界条件"}).status_code == 200
    sessions = examiner_client.get("/api/sessions").json()
    summary = next(item for item in sessions if item["id"] == sid)
    assert summary["candidate_name"] == "测试考生"
    assert summary["status"] == "active"
    assert summary["event_count"] >= 2
    assert examiner_client.get(f"/api/sessions/{sid}").json()["notes"] == "正在分析边界条件"


def test_session_git_history_keeps_previous_code_versions():
    created = client.post("/api/sessions").json()
    sid = created["id"]
    path = created["task"]["editable"][0]
    original = created["files"][path]
    changed = original + "\n# history marker\n"
    assert client.put(f"/api/sessions/{sid}/file", json={"path": path, "content": changed}).status_code == 200
    versions = client.get(f"/api/sessions/{sid}/versions").json()
    assert len(versions) == 2
    previous = client.get(f"/api/sessions/{sid}/versions/{versions[-1]['commit']}", params={"path": path})
    assert previous.status_code == 200
    assert previous.json()["content"] == original
    assert examiner_client.get(f"/api/sessions/{sid}/versions").status_code == 200


def test_session_code_rollback_restores_previous_version():
    created = client.post("/api/sessions").json()
    sid = created["id"]
    path = created["task"]["editable"][0]
    original = created["files"][path]
    changed = original + "\n# history marker\n"
    assert client.put(f"/api/sessions/{sid}/file", json={"path": path, "content": changed}).status_code == 200
    versions = client.get(f"/api/sessions/{sid}/versions").json()
    initial_commit = versions[-1]["commit"]
    restored = client.post(f"/api/sessions/{sid}/versions/{initial_commit}/restore", json={"path": path})
    assert restored.status_code == 200
    assert restored.json()["unchanged"] is False
    assert restored.json()["files"][path] == original
    assert len(client.get(f"/api/sessions/{sid}/versions").json()) == 3
    # 考官无权限替考生回退
    assert examiner_client.post(f"/api/sessions/{sid}/versions/{initial_commit}/restore", json={"path": path}).status_code == 403
    # 提交后不能回退
    assert client.post(f"/api/sessions/{sid}/submit").json()["status"] == "submitted"
    assert client.post(f"/api/sessions/{sid}/versions/{initial_commit}/restore", json={"path": path}).status_code == 409


def test_examiner_creates_configured_exam_and_candidates_join():
    created = examiner_client.post("/api/exams", json={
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
    assert joined.json()["candidate_name"] == "测试考生"
    # 考试码可复用：第二位候选人加入同一场考试，得到独立 session（多人隔离）
    joined2 = client.post("/api/exams/join", json={
        "exam_code": exam["exam_code"], "candidate_name": "另一位",
    })
    assert joined2.status_code == 200
    assert joined2.json()["id"] != joined.json()["id"]
    assert joined2.json()["candidate_name"] == "测试考生"
    # ai_limit=0：候选人调用 AI 会被拒绝
    limited = client.post(f"/api/sessions/{joined.json()['id']}/agent", json={"prompt": "请提示一下"})
    assert limited.status_code == 429


def test_create_exam_unknown_task_rejected():
    assert examiner_client.post("/api/exams", json={"task_id": "no-such-task"}).status_code == 404
    assert client.get("/api/exams/NO-SUCH/preview").status_code == 404


def test_p0_attempt_limit_assignment_controls_and_server_auto_submit():
    assigned = examiner_client.post("/api/exams", json={
        "task_id": "backend-decimal-fix", "candidate_user_ids": [client.get('/api/auth/me').json()['id']],
        "duration_minutes": 30, "max_attempts": 1,
    }).json()
    joined = client.post("/api/exams/join", json={"exam_code": assigned["exam_code"]})
    assert joined.status_code == 200
    assert client.post("/api/exams/join", json={"exam_code": assigned["exam_code"]}).status_code == 409
    sid = joined.json()["id"]
    paused = examiner_client.post(f"/api/exams/{sid}/control", json={"action": "pause"})
    assert paused.status_code == 200 and paused.json()["status"] == "paused"
    assert client.put(f"/api/sessions/{sid}/notes", json={"text": "paused"}).status_code == 409
    resumed = examiner_client.post(f"/api/exams/{sid}/control", json={"action": "resume"})
    assert resumed.status_code == 200 and resumed.json()["status"] == "active"
    with db() as conn:
        conn.execute("UPDATE sessions SET deadline_at='2000-01-01T00:00:00+00:00' WHERE id=?", (sid,))
    expired = client.get(f"/api/sessions/{sid}").json()
    assert expired["status"] == "submitted"
    assert expired["auto_submitted"] is True
    assert expired["submission"]["reason"] == "time_expired"


def test_p0_optimistic_revision_and_backup():
    session = client.post("/api/sessions").json()
    path = session["task"]["editable"][0]
    first = client.put(f"/api/sessions/{session['id']}/file", json={
        "path": path, "content": session["files"][path] + "\n# revision one", "revision": 0,
    })
    assert first.status_code == 200 and first.json()["revision"] == 1
    conflict = client.put(f"/api/sessions/{session['id']}/file", json={
        "path": path, "content": "stale", "revision": 0,
    })
    assert conflict.status_code == 409
    backup = examiner_client.post("/api/admin/backup")
    assert backup.status_code == 200 and backup.json()["bytes"] > 0


def test_syntax_check_never_executes_code():
    assert structural_check("def calculate_total(\n", "calculate_total")["status"] == "syntax_error"
    assert structural_check("print('hi')", "calculate_total")["status"] == "structural"
    # 入口函数/类名可配置，支持类入口（如 LRUCache）
    assert structural_check("class LRUCache:\n    pass\n", "LRUCache")["status"] == "structural"
    assert structural_check("def two_sum(a, b):\n    pass\n", "calculate_total")["status"] == "structural"


def test_score_logic():
    events = [
        {"id": 1, "type": "tests_ran", "detail": {"passed": 3, "total": 10}},
        {"id": 2, "type": "code_edited", "detail": {}},
        {"id": 3, "type": "agent_prompt", "detail": {"mode": "live"}},
        {"id": 4, "type": "agent_reply", "detail": {"mode": "live"}},
        {"id": 5, "type": "tests_ran", "detail": {"passed": 8, "total": 10}},
    ]
    result = {"passed": 8, "total": 10, "visible_passed": 4, "visible_total": 4,
              "hidden_passed": 4, "hidden_total": 6}
    score = score_session(events, result, "this note explains the root cause", {"checklist": ["a", "b"]})
    assert score["result"] == 40            # 公开 20 + 隐藏 20
    assert score["result_visible"] == 20
    assert score["result_hidden"] == 20
    assert score["process"] == 20           # 分析/复现/验证/收敛 各 5
    assert score["agent"] == 15             # 调用/验证/收敛 各 5
    assert score["quality"] is None
    assert score["auto_subtotal"] == 75
    assert score["max_auto"] == 85
    assert score["framework_auto_max"] == 85
    assert score["checklist"] == ["a", "b"]


def test_score_result_marks_stale_final_code_as_untested():
    # 最后一次编辑发生在最后一次测试之后：最终代码未被测试，正确性应判"待测"而非误判。
    events = [
        {"id": 1, "type": "tests_ran", "detail": {"passed": 10, "total": 10}},
        {"id": 2, "type": "code_edited", "detail": {}},
    ]
    result = {"passed": 10, "total": 10, "visible_passed": 4, "visible_total": 4,
              "hidden_passed": 6, "hidden_total": 6}
    score = score_session(events, result, "", {"checklist": []})
    assert score["result"] is None
    assert "未运行测试" in score["result_note"]


def test_simulated_agent_does_not_award_ai_score():
    score = score_session(
        [{"id":1,"type":"agent_prompt","detail":{"mode":"demo"}},
         {"id":2,"type":"agent_reply","detail":{"mode":"demo"}}],
        {"status":"structural", "passed":None, "total":None}, "", {"checklist": []})
    assert score["agent"] is None
    assert score["result"] is None
    assert score["max_auto"] == 20


def test_manual_grade_flow_and_integrity():
    created = client.post("/api/sessions").json()
    sid = created["id"]
    client.post(f"/api/sessions/{sid}/submit")
    before = examiner_client.get(f"/api/sessions/{sid}").json()
    assert before["submission"]["score"]["quality"] is None
    graded = examiner_client.post(f"/api/sessions/{sid}/grade", json={"quality": 12, "comment": "边界处理完整"})
    assert graded.status_code == 200
    score = graded.json()["submission"]["score"]
    assert score["quality"] == 12
    assert score["quality_comment"] == "边界处理完整"
    assert score["total"] == round(score["auto_subtotal"] + 12, 1)
    assert graded.json()["manual_grade_integrity"] is True
    # 越界评分应被拒绝
    assert examiner_client.post(f"/api/sessions/{sid}/grade", json={"quality": 16, "comment": ""}).status_code == 422


def test_qwen_live_api_mocked_and_key_is_not_exposed(monkeypatch):
    """Runs a fake HTTP transport; no paid or live API request is made."""
    import json
    import httpx
    import app as server

    monkeypatch.setenv("LLM_API_KEY", "sk-test-secret-never-publish")
    monkeypatch.setenv("LLM_MODEL", "qwen-flash")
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
    monkeypatch.setenv("LLM_MODEL", "qwen-flash")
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
    assert len(tasks) >= 19
    assert {t["role"] for t in tasks} == {"前端工程师", "后端工程师", "LLM 工程师", "Research Scientist"}
    for t in tasks:
        assert "hidden_tests" not in t
        assert t.get("id")
        assert t.get("title")
        assert t.get("type") in ("bug-fix", "feature", "algorithm")


def test_examiner_can_version_and_archive_question_bank_tasks():
    assert examiner_client.get("/question-bank").status_code == 200
    assert client.get("/question-bank").status_code == 403
    assert client.get("/api/admin/tasks").status_code == 403

    source = next(task for task in examiner_client.get("/api/admin/tasks").json()
                  if task["id"] == "backend-decimal-fix")
    definition = {key: value for key, value in source.items() if key != "active"}
    definition["id"] = "test-versioned-task"
    definition["title"] = "Version one"
    created = examiner_client.post("/api/admin/tasks", json=definition)
    assert created.status_code == 200
    assert created.json()["version"] == 1

    first_exam = examiner_client.post("/api/exams", json={
        "task_id": definition["id"], "task_version": 1, "max_attempts": 2,
    }).json()
    updated = {**definition, "title": "Version two"}
    updated["hidden_tests"] = definition["hidden_tests"] + "\n# version two"
    saved = examiner_client.put(f"/api/admin/tasks/{definition['id']}", json=updated)
    assert saved.status_code == 200
    assert saved.json()["version"] == 2
    assert examiner_client.put(f"/api/admin/tasks/{definition['id']}", json=updated).status_code == 409

    old_exam = examiner_client.get(f"/api/sessions/{first_exam['id']}").json()
    assert old_exam["task"]["title"] == "Version one"
    assert old_exam["task_version"] == 1
    joined = client.post("/api/exams/join", json={"exam_code": first_exam["exam_code"]})
    assert joined.status_code == 200
    assert joined.json()["task"]["title"] == "Version one"
    assert joined.json()["task_version"] == 1

    current = next(task for task in client.get("/api/tasks").json()
                   if task["id"] == definition["id"])
    assert current["title"] == "Version two"
    assert current["version"] == 2
    assert "hidden_tests" not in current

    archived = examiner_client.post(f"/api/admin/tasks/{definition['id']}/archive")
    assert archived.status_code == 200
    assert definition["id"] not in {task["id"] for task in client.get("/api/tasks").json()}
    assert client.get(f"/api/sessions/{joined.json()['id']}").json()["task"]["title"] == "Version one"
    assert examiner_client.post("/api/exams", json={"task_id": definition["id"]}).status_code == 404


def test_tasks_filter_by_role():
    backend = client.get("/api/tasks", params={"role": "后端工程师"}).json()
    assert backend
    assert all(t["role"] == "后端工程师" for t in backend)


def test_recommendation_strictly_filters_each_role():
    for role in ("前端工程师", "后端工程师", "LLM 工程师", "Research Scientist"):
        recs = examiner_client.get("/api/tasks/recommend", params={"role": role}).json()
        assert recs
        assert all(r["task"]["role"] == role for r in recs)
        assert all(r["score"] >= 10 for r in recs)
        assert all("hidden_tests" not in r["task"] for r in recs)


def test_frontend_tasks_declare_node_isolation_runtime():
    tasks = client.get("/api/tasks", params={"role": "前端工程师"}).json()
    assert len(tasks) == 4
    assert all(t["runtime"] == "node" for t in tasks)
    assert all(t["image"] == "node:22-slim" for t in tasks)
    assert structural_check("export function todoReducer() {}", "todoReducer", "node")["status"] == "structural"


def test_python_runner_preinstalls_numpy():
    runner = Path(__file__).parents[1] / "runners" / "python"
    content = (runner / "Dockerfile").read_text(encoding="utf-8")
    dependencies = (runner / "requirements.txt").read_text(encoding="utf-8")
    assert PYTHON_RUNNER_IMAGE == "tracelab-python-runner:3.12-v1"
    assert "runner-requirements.txt" in content
    assert "numpy==" in dependencies


def test_c_and_cpp_tasks_use_isolated_gcc_runner():
    tasks = {task["id"]: task for task in client.get("/api/tasks").json()}
    c_task = tasks["backend-c-sum"]
    cpp_task = tasks["backend-cpp-unique"]
    assert c_task["runtime"] == "c" and c_task["entry"]["file"].endswith(".c")
    assert cpp_task["runtime"] == "cpp" and cpp_task["entry"]["file"].endswith(".cpp")
    assert c_task["image"] == cpp_task["image"] == GCC_RUNNER_IMAGE
    assert "hidden_tests" not in c_task and "hidden_tests" not in cpp_task
    assert structural_check("long long sum_array(const int *v, size_t n) { return 0; }", "sum_array", "c")["status"] == "structural"
    assert structural_check("std::vector<int> stable_unique(const std::vector<int>& v) { return v; }", "stable_unique", "cpp")["status"] == "structural"
    assert "找不到" in structural_check("int main(void) { return 0; }", "sum_array", "c")["summary"]
    dockerfile = Path(__file__).parents[1] / "runners" / "gcc" / "Dockerfile"
    assert "gcc:14" in dockerfile.read_text(encoding="utf-8")


def test_cpp_runner_uses_executable_tmpfs_and_parses_native_results(monkeypatch):
    import app as app_module
    from tasks import get_task

    captured = {}

    class Completed:
        returncode = 0
        stdout = "TRACELAB_RESULT 3 3\n"
        stderr = ""

    monkeypatch.setattr(app_module.shutil, "which", lambda command: "/usr/bin/docker")
    monkeypatch.setattr(app_module.subprocess, "run", lambda command, **kwargs: captured.setdefault("command", command) and Completed())
    task = get_task("backend-cpp-unique")
    result = isolated_tests(task, task["starter"])
    assert result["status"] == "passed" and result["passed"] == result["total"] == 6
    assert "--tmpfs=/tmp:rw,nosuid,size=16m" in captured["command"]
    assert "g++" in captured["command"][-1]


def test_docker_queue_never_exceeds_four_concurrent_slots():
    queue = DockerTestQueue(max_concurrent=4, max_queued=32, wait_timeout=5)
    lock = threading.Lock()
    barrier = threading.Barrier(12)
    active = 0
    peak = 0
    completed = []

    def worker(index):
        nonlocal active, peak
        barrier.wait()
        queue.acquire(f"candidate-{index}")
        try:
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.04)
            with lock:
                active -= 1
                completed.append(index)
        finally:
            queue.release(f"candidate-{index}")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=3)

    assert len(completed) == 12
    assert peak == 4
    assert queue.status("candidate-0")["active"] == 0
    assert queue.status("candidate-0")["queued"] == 0


def test_docker_queue_rejects_duplicate_session():
    queue = DockerTestQueue(max_concurrent=4, max_queued=32, wait_timeout=1)
    queue.acquire("same-session")
    try:
        try:
            queue.acquire("same-session")
            assert False, "duplicate session should be rejected"
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 409
    finally:
        queue.release("same-session")


def test_candidate_terminal_uses_visible_snapshot_and_stays_in_workspace(monkeypatch):
    import app as server

    session = client.post("/api/sessions").json()
    sid = session["id"]
    created = client.put(f"/api/sessions/{sid}/file", json={
        "path": "app/helpers/example.py", "content": "print('candidate file')\n",
    })
    assert created.status_code == 200

    seen = {}

    def fake_container(work, task, command, cwd):
        seen["command"] = command
        seen["cwd"] = cwd
        seen["helper"] = (work / "app/helpers/example.py").read_text(encoding="utf-8")
        seen["hidden"] = (work / "tests/test_hidden.py").exists()
        return {"cwd": cwd, "exit_code": 0, "status": "finished", "output": "example.py\n"}

    monkeypatch.setattr(server.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(server, "run_terminal_container", fake_container)

    changed = client.post(f"/api/sessions/{sid}/terminal", json={"command": "cd app"})
    assert changed.status_code == 200 and changed.json()["cwd"] == "app"
    listed = client.post(f"/api/sessions/{sid}/terminal", json={"command": "ls", "cwd": "app/helpers"})
    assert listed.status_code == 200 and listed.json()["output"] == "example.py\n"
    assert seen == {"command": "ls", "cwd": "app/helpers", "helper": "print('candidate file')\n", "hidden": False}
    assert client.post(f"/api/sessions/{sid}/terminal", json={"command": "cd ../../", "cwd": "app"}).status_code == 422
    assert client.post(f"/api/sessions/{sid}/terminal", json={"command": "ls", "cwd": "../"}).status_code == 422
    assert client.post(f"/api/sessions/{sid}/terminal", json={"command": "pwd\nls"}).status_code == 422
    assert examiner_client.post(f"/api/sessions/{sid}/terminal", json={"command": "ls"}).status_code == 403
    assert any(item["type"] == "terminal_command" for item in client.get(f"/api/sessions/{sid}").json()["events"])


def parse_sse_events(raw_text):
    import json

    events = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def test_agent_stream_demo_mode_emits_sse_chunks_and_persists_events(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    sid = client.post("/api/sessions").json()["id"]
    with client.stream("POST", f"/api/sessions/{sid}/agent/stream", json={"prompt": "怎么定位精度错误？"}) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        body = "".join(resp.iter_text())

    events = parse_sse_events(body)
    assert events[0] == ("start", {"mode": "demo", "model": None})
    deltas = [payload["content"] for name, payload in events if name == "delta"]
    assert len(deltas) >= 2
    assert events[-1][0] == "done"
    done = events[-1][1]
    assert done["mode"] == "demo"
    assert done["model"] is None
    assert done["answer"] == "".join(deltas)

    latest = client.get(f"/api/sessions/{sid}").json()
    assert latest["ai_used"] == 1
    prompts = [ev for ev in latest["events"] if ev["type"] == "agent_prompt"]
    replies = [ev for ev in latest["events"] if ev["type"] == "agent_reply"]
    assert len(prompts) == 1 and prompts[0]["detail"]["prompt"] == "怎么定位精度错误？"
    assert len(replies) == 1 and replies[0]["detail"]["answer"] == done["answer"]
    assert replies[0]["detail"]["mode"] == "demo"


def test_agent_stream_live_qwen_mocked_parses_sse_usage_and_hides_key(monkeypatch):
    import json
    import httpx
    import app as server

    monkeypatch.setenv("LLM_API_KEY", "sk-test-secret-never-publish")
    monkeypatch.setenv("LLM_MODEL", "qwen-flash")
    monkeypatch.setenv("LLM_MODEL", "qwen-flash")
    monkeypatch.setenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    seen = []

    def handler(request):
        assert str(request.url) == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer sk-test-secret-never-publish"
        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["stream_options"] == {"include_usage": True}
        assert payload["model"] == "qwen-flash"
        seen.append(payload)
        sse_body = (
            'data: {"choices":[{"delta":{"content":"先检查 "}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"Decimal 边界。"}}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":50,"completion_tokens":12,"total_tokens":62}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse_body.encode("utf-8"))

    original_async_client = httpx.AsyncClient
    monkeypatch.setattr(server.httpx, "AsyncClient", lambda *a, **kw: original_async_client(*a, transport=httpx.MockTransport(handler), **kw))

    sid = client.post("/api/sessions").json()["id"]
    with client.stream("POST", f"/api/sessions/{sid}/agent/stream", json={"prompt": "为什么会有精度误差？"}) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        raw = "".join(resp.iter_text())

    assert "sk-test-secret-never-publish" not in raw
    assert len(seen) == 1
    events = parse_sse_events(raw)
    assert events[0] == ("start", {"mode": "live", "model": "qwen-flash"})
    deltas = [payload["content"] for name, payload in events if name == "delta"]
    assert deltas == ["先检查 ", "Decimal 边界。"]
    assert events[-1] == ("done", {
        "answer": "先检查 Decimal 边界。",
        "mode": "live",
        "model": "qwen-flash",
        "usage": {"prompt_tokens": 50, "completion_tokens": 12, "total_tokens": 62},
    })

    latest = client.get(f"/api/sessions/{sid}").json()
    replies = [ev for ev in latest["events"] if ev["type"] == "agent_reply"]
    assert len(replies) == 1
    assert replies[0]["detail"]["answer"] == "先检查 Decimal 边界。"
    assert replies[0]["detail"]["mode"] == "live"
    assert replies[0]["detail"]["usage"]["total_tokens"] == 62


def test_agent_stream_upstream_error_emits_error_event_without_leaking_key(monkeypatch):
    import httpx
    import app as server

    monkeypatch.setenv("LLM_API_KEY", "sk-test-secret-never-publish")
    monkeypatch.setenv("LLM_MODEL", "qwen-flash")
    original_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        server.httpx,
        "AsyncClient",
        lambda *a, **kw: original_async_client(
            *a,
            transport=httpx.MockTransport(lambda req: httpx.Response(401, text="SECRET sk-test-secret-never-publish")),
            **kw,
        ),
    )

    sid = client.post("/api/sessions").json()["id"]
    with client.stream("POST", f"/api/sessions/{sid}/agent/stream", json={"prompt": "请帮我分析"}) as resp:
        assert resp.status_code == 200
        raw = "".join(resp.iter_text())

    assert "sk-test-" not in raw
    events = parse_sse_events(raw)
    assert events[0] == ("start", {"mode": "live", "model": "qwen-flash"})
    assert events[-1][0] == "error"
    assert events[-1][1]["status"] == 502
    assert "401" in events[-1][1]["detail"]
    assert "地域" in events[-1][1]["detail"]

    latest = client.get(f"/api/sessions/{sid}").json()
    assert sum(1 for ev in latest["events"] if ev["type"] == "agent_prompt") == 1
    assert sum(1 for ev in latest["events"] if ev["type"] == "agent_reply") == 0


def test_agent_stream_enforces_ai_limit_active_state_and_role():
    exam = examiner_client.post("/api/exams", json={
        "task_id": "backend-decimal-fix", "duration_minutes": 30, "ai_limit": 0, "max_attempts": 1,
    }).json()
    sid = client.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()["id"]
    assert client.post(f"/api/sessions/{sid}/agent/stream", json={"prompt": "提示"}).status_code == 429
    assert examiner_client.post(f"/api/sessions/{sid}/agent/stream", json={"prompt": "提示"}).status_code == 403

    active_sid = client.post("/api/sessions").json()["id"]
    assert client.post(f"/api/sessions/{active_sid}/submit").status_code == 200
    assert client.post(f"/api/sessions/{active_sid}/agent/stream", json={"prompt": "提交后提问"}).status_code == 409


def test_qwen_controller_parse_action():
    import app as app_module
    ctrl = app_module.QwenModelController
    assert ctrl._parse_action('{"action":"list_files","arguments":{}}')["action"] == "list_files"
    raw = '好的，下一步：\n```json\n{"action":"finish_task","arguments":{"summary":"完成"}}\n```'
    assert ctrl._parse_action(raw) == {"action": "finish_task", "arguments": {"summary": "完成"}}
    # Handles extra braces, prose with braces, or trailing extra JSON
    noisy = '思考：{note}\n{"action":"read_file","arguments":{"path":"app/url.py"}}}\n{"extra":1}'
    assert ctrl._parse_action(noisy) == {"action": "read_file", "arguments": {"path": "app/url.py"}}
    try:
        ctrl._parse_action("没有 JSON")
        assert False, "非法输出应当抛 ValueError"
    except ValueError:
        pass


def test_qwen_controller_next_action_calls_model(monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module, "agent_mode", lambda: "live")
    captured = {}

    async def fake_call_qwen(messages, max_tokens=900):
        captured["messages"] = messages
        return '```json\n{"action":"finish_task","arguments":{"summary":"done"}}\n```', {}

    monkeypatch.setattr(app_module, "call_qwen", fake_call_qwen)
    ctrl = app_module.QwenModelController(readme="实现 sum_array")
    action = ctrl.next_action({"task": "数组求和", "files": ["src/sum.c"]}, [])
    assert action == {"action": "finish_task", "arguments": {"summary": "done"}}
    assert "数组求和" in captured["messages"][1]["content"]
    assert "实现 sum_array" in captured["messages"][1]["content"]


def test_harness_runtime_config_defaults_and_node():
    import app as app_module
    img, cmd = app_module._harness_runtime_config({"runtime": "python"})
    assert img == app_module.PYTHON_RUNNER_IMAGE
    assert "unittest" in cmd
    img2, cmd2 = app_module._harness_runtime_config({"runtime": "node", "image": "node:22-slim", "test_command": ["node", "--test"]})
    assert img2 == "node:22-slim"
    assert cmd2 == ["node", "--test"]
    img_c, _ = app_module._harness_runtime_config({"runtime": "c"})
    img_cpp, _ = app_module._harness_runtime_config({"runtime": "cpp"})
    assert img_c == app_module.GCC_RUNNER_IMAGE
    assert img_cpp == app_module.GCC_RUNNER_IMAGE


def test_qwen_controller_history_preserves_file_and_test_output():
    import app as app_module
    from harness import HarnessEvent

    long_code = "def calculate_total(prices, discount_percent=0):\n" + ("    # line\n" * 60) + "    return '0.00'\n"
    history = [
        HarnessEvent(1, "run_started", {"task": "修复精度"}),
        HarnessEvent(2, "model_request", {"step": 1}),
        HarnessEvent(3, "model_action", {"step": 1, "action": "read_file", "arguments": {"path": "app/pricing.py"}}),
        HarnessEvent(4, "tool_started", {"step": 1, "tool": "read_file"}),
        HarnessEvent(5, "tool_finished", {"step": 1, "tool": "read_file", "result": {"path": "app/pricing.py", "content": long_code}}),
        HarnessEvent(6, "model_error", {"step": 2, "error": "模型未返回 JSON 动作"}),
        HarnessEvent(7, "tool_finished", {"step": 3, "tool": "run_tests", "result": {"exit_code": 1, "timed_out": False, "sandbox": True, "stdout": "", "stderr": "AssertionError: '0.04' != '0.05'"}}),
    ]
    rendered = app_module.QwenModelController._recent_history(history)
    assert "return '0.00'" in rendered
    assert "AssertionError: '0.04' != '0.05'" in rendered
    assert "动作格式错误" in rendered


def test_harness_live_mode_rejects_without_api_key_and_events_endpoint():
    sid = client.post("/api/sessions").json()["id"]
    resp = client.post("/api/harness/runs", json={"session_id": sid, "mode": "live"})
    assert resp.status_code == 400
    assert "LLM_API_KEY" in resp.json()["detail"]

    run_resp = client.post(
        "/api/harness/runs",
        json={"session_id": sid, "actions": [{"action": "list_files"}, {"action": "finish_task", "arguments": {"summary": "ok"}}]},
    )
    assert run_resp.status_code == 200
    run_id = run_resp.json()["run_id"]
    events_resp = client.get(f"/api/harness/runs/{run_id}/events")
    assert events_resp.status_code == 200
    assert events_resp.json()["run_id"] == run_id


def test_agent_loop_directly_edits_session_files_and_protects_readonly(monkeypatch):
    import json
    import app as server

    monkeypatch.setenv("LLM_API_KEY", "sk-test-loop-key")
    monkeypatch.setenv("LLM_MODEL", "qwen-flash")

    sid = client.post("/api/sessions").json()["id"]
    initial = client.get(f"/api/sessions/{sid}").json()
    entry_file = initial["task"]["editable"][0]
    readonly_file = next(p for p in initial["files"] if p not in initial["task"]["editable"])
    original_readonly = initial["files"][readonly_file]

    scripted_responses = iter([
        json.dumps({"action": "read_file", "arguments": {"path": entry_file}}),
        json.dumps({"action": "write_file", "arguments": {"path": readonly_file, "content": "# should fail"}}),
        json.dumps({"action": "write_file", "arguments": {"path": entry_file, "content": "# edited by agent\ndef calculate_total(prices, discount_percent=0):\n    return '0.00'\n"}}),
        json.dumps({"action": "finish_task", "arguments": {"summary": f"已直接修改 {entry_file}"}}),
    ])

    async def fake_call_qwen(messages, max_tokens=2400):
        # Verify user instruction is included in prompt
        assert "帮我直接修改入口文件" in messages[1]["content"]
        return next(scripted_responses), {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}

    monkeypatch.setattr(server, "call_qwen", fake_call_qwen)

    with client.stream("POST", f"/api/sessions/{sid}/agent/loop", json={"prompt": "帮我直接修改入口文件"}) as resp:
        assert resp.status_code == 200
        raw = "".join(resp.iter_text())

    events = parse_sse_events(raw)
    assert events[0][0] == "start"
    assert events[0][1]["mode"] == "live"
    assert events[0][1]["run_id"]
    file_updates = [payload for name, payload in events if name == "file_updated"]
    assert len(file_updates) == 1
    assert file_updates[0]["path"] == entry_file
    assert "# edited by agent" in file_updates[0]["content"]
    assert events[-1][0] == "done"
    assert events[-1][1]["changed_files"] == [entry_file]
    assert events[-1][1]["status"] == "completed"

    updated = client.get(f"/api/sessions/{sid}").json()
    assert "# edited by agent" in updated["files"][entry_file]
    assert updated["files"][readonly_file] == original_readonly
    assert updated["revision"] == initial["revision"] + 1
    replies = [ev for ev in updated["events"] if ev["type"] == "agent_reply"]
    assert len(replies) == 1
    assert replies[0]["detail"]["changed_files"] == [entry_file]


def test_agent_loop_demo_mode_falls_back_cleanly(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    sid = client.post("/api/sessions").json()["id"]
    with client.stream("POST", f"/api/sessions/{sid}/agent/loop", json={"prompt": "帮我分析精度问题"}) as resp:
        assert resp.status_code == 200
        raw = "".join(resp.iter_text())

    events = parse_sse_events(raw)
    assert events[0][0] == "start" and events[0][1]["mode"] == "demo"
    assert events[-1][0] == "done" and events[-1][1]["mode"] == "demo"
    assert events[-1][1]["answer"]
