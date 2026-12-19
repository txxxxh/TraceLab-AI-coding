import time


def test_harness_api_runs_and_exposes_events(candidate_client):
    client = candidate_client["client"]
    sid=client.post('/api/sessions').json()['id']
    response=client.post('/api/harness/runs',json={'session_id':sid,'actions':[{'action':'list_files'},{'action':'finish_task','arguments':{'summary':'verified'}}]})
    assert response.status_code==200; run_id=response.json()['run_id']; deadline=time.time()+3
    while time.time()<deadline:
        state=client.get(f'/api/harness/runs/{run_id}').json()
        if state['status'] in {'completed','failed','aborted','timeout'}: break
        time.sleep(.02)
    assert state['status']=='completed'; assert any(e['type']=='tool_finished' for e in state['events'])


def test_session_code_rollback_restores_previous_version(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner_client = examiner_client["client"]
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


def test_agent_stream_demo_mode_emits_sse_chunks_and_persists_events(monkeypatch, candidate_client):
    client = candidate_client["client"]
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


def test_agent_stream_live_qwen_mocked_parses_sse_usage_and_hides_key(monkeypatch, candidate_client):
    client = candidate_client["client"]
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


def test_agent_stream_upstream_error_emits_error_event_without_leaking_key(monkeypatch, candidate_client):
    client = candidate_client["client"]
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


def test_agent_stream_enforces_ai_limit_active_state_and_role(candidate_client, examiner_client):
    client = candidate_client["client"]
    examiner_client = examiner_client["client"]
    exam = examiner_client.post("/api/exams", json={
        "task_id": "backend-config-parse", "duration_minutes": 30, "ai_limit": 0, "max_attempts": 1,
    }).json()
    sid = client.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()["id"]
    assert client.post(f"/api/sessions/{sid}/agent/stream", json={"prompt": "提示"}).status_code == 429
    assert examiner_client.post(f"/api/sessions/{sid}/agent/stream", json={"prompt": "提示"}).status_code == 403

    active_sid = client.post("/api/sessions").json()["id"]
    assert client.post(f"/api/sessions/{active_sid}/submit").status_code == 200
    assert client.post(f"/api/sessions/{active_sid}/agent/stream", json={"prompt": "提交后提问"}).status_code == 409


def test_qwen_controller_parse_action(isolated_app):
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


def test_qwen_controller_next_action_calls_model(monkeypatch, isolated_app):
    import app as app_module
    monkeypatch.setattr(app_module, "agent_mode", lambda: "live")
    captured = {}

    async def fake_stream(messages, max_tokens, json_mode):
        assert json_mode
        captured["messages"] = messages
        yield "delta", '```json\n{"action":"finish_task","arguments":{"summary":"done"}}\n```'

    monkeypatch.setattr(app_module, "stream_qwen", fake_stream)
    ctrl = app_module.QwenModelController(readme="实现 sum_array")
    action = ctrl.next_action({"task": "数组求和", "files": ["src/sum.c"]}, [])
    assert action == {"action": "finish_task", "arguments": {"summary": "done"}}
    assert "数组求和" in captured["messages"][1]["content"]
    assert "实现 sum_array" in captured["messages"][1]["content"]


def test_harness_runtime_config_defaults_and_node(isolated_app):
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


def test_qwen_controller_history_preserves_file_and_test_output(isolated_app):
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


def test_harness_live_mode_rejects_without_api_key_and_events_endpoint(candidate_client):
    client = candidate_client["client"]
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


def test_agent_loop_directly_edits_session_files_and_protects_readonly(monkeypatch, candidate_client):
    client = candidate_client["client"]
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

    async def fake_stream(messages, max_tokens, json_mode):
        assert json_mode
        # Verify user instruction is included in prompt
        assert "帮我直接修改入口文件" in messages[1]["content"]
        for char in next(scripted_responses):
            yield "delta", char
        yield "usage", {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}

    monkeypatch.setattr(server, "stream_qwen", fake_stream)

    with client.stream("POST", f"/api/sessions/{sid}/agent/loop", json={"prompt": "帮我直接修改入口文件", "intent": "edit"}) as resp:
        assert resp.status_code == 200
        raw = "".join(resp.iter_text())

    events = parse_sse_events(raw)
    assert events[0][0] == "start"
    assert events[0][1]["mode"] == "live"
    assert events[0][1]["run_id"]
    file_updates = [payload for name, payload in events if name == "file_updated"]
    assert len(file_updates) == 1
    answers = [d["content"] for name, d in events if name == "delta"]
    assert len(answers) > 1 and "".join(answers) == events[-1][1]["answer"]
    assert events[-1][1]["usage"]["total_tokens"] == 60
    kinds = [name for name, _ in events]
    assert kinds.index("code_delta") < kinds.index("file_updated") < kinds.index("delta")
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


def test_agent_loop_demo_mode_falls_back_cleanly(monkeypatch, candidate_client):
    client = candidate_client["client"]
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    sid = client.post("/api/sessions").json()["id"]
    with client.stream("POST", f"/api/sessions/{sid}/agent/loop", json={"prompt": "帮我分析精度问题"}) as resp:
        assert resp.status_code == 200
        raw = "".join(resp.iter_text())

    events = parse_sse_events(raw)
    assert events[0][0] == "start" and events[0][1]["mode"] == "demo"
    assert events[-1][0] == "done" and events[-1][1]["mode"] == "demo"
    assert events[-1][1]["answer"]


def test_empty_version_can_be_previewed_and_restored(session_factory, candidate_client):
    session = session_factory()
    client = candidate_client["client"]
    base = "/api/sessions/" + session["id"]
    path = session["task"]["editable"][0]
    assert client.put(base + "/file", json={"path": path, "content": ""}).is_success
    commit = client.get(base + "/versions").json()[0]["commit"]
    url = base + "/versions/" + commit
    assert client.get(url, params={"path": path}).json()["content"] == ""
    assert client.put(base + "/file", json={"path": path, "content": "# changed"}).is_success
    assert client.post(url + "/restore", json={"path": path}).json()["files"][path] == ""


def test_agent_permissions_and_streamed_patch(monkeypatch, candidate_client, isolated_app):
    import json

    client = candidate_client["client"]
    initial = client.post("/api/sessions").json()
    url = "/api/sessions/" + initial["id"]
    path = initial["task"]["editable"][0]
    old = initial["files"][path]
    new = '# 中文 "引号" 😀\n' + old
    patch = {"action": "edit_file", "arguments": {"path": path, "old_text": old, "new_text": new}}
    finish = {"action": "finish_task", "arguments": {"summary": "完成\n检查"}}
    script = iter([patch, finish, finish, patch, finish])

    async def stream(*args, **kwargs):
        for char in json.dumps(next(script)):
            yield "delta", char

    monkeypatch.setenv("LLM_API_KEY", "test-only")
    monkeypatch.setattr(isolated_app, "stream_qwen", stream)

    def run(intent):
        response = client.post(url + "/agent/loop", json={"prompt": "测试", "intent": intent})
        assert response.is_success
        return parse_sse_events(response.text)

    readonly = run("analyze")
    assert not any(k in ("file_updated", "code_delta") for k, _ in readonly)
    assert client.get(url).json()["files"][path] == old
    edited = run("edit")
    assert "".join(d["content"] for k, d in edited if k == "code_delta") == new
    assert "".join(d["content"] for k, d in edited if k == "delta") == "完成\n检查"
    assert edited[-1][1]["changed_files"] == [path]
    assert client.get(url).json()["files"][path] == new


def test_agent_cannot_overwrite_newer_revision(candidate_client, isolated_app):
    import pytest

    client = candidate_client["client"]
    session = client.post("/api/sessions").json()
    path = session["task"]["editable"][0]
    url = "/api/sessions/" + session["id"]
    assert client.put(url + "/file", json={"path": path, "content": "# manual"}).is_success
    with pytest.raises(ValueError, match="已阻止覆盖"):
        isolated_app._apply_session_file_write(
            session["id"], session["task"], path, "# agent", expected_revision=session["revision"])
    assert client.get(url).json()["files"][path] == "# manual"


def test_qwen_range_index_paths_and_repeated_reads(monkeypatch, isolated_app, tmp_path):
    import app
    import json
    import pytest
    from harness import HarnessEvent, HarnessRunner
    from tasks.course_range_index import TASK

    for name, content in TASK["starter"].items():
        target = tmp_path / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(content, encoding="utf-8")
    monkeypatch.setattr(app, "agent_mode", lambda: "live")
    args = {"path": "repo/TDB-main/replay.h"}

    async def fake_stream(messages, **kwargs):
        listing = messages[1]["content"].split("当前工作区文件：")[1]
        assert "repo/replay.h" in listing and "tests/public.cpp" in listing
        yield "delta", json.dumps({"action": "read_file", "arguments": args})

    monkeypatch.setattr(app, "stream_qwen", fake_stream)
    ctrl = app.QwenModelController(readme=TASK["starter"]["README.md"], editable_files=TASK["editable"])
    runner = HarnessRunner(tmp_path, ctrl)
    ctx = runner.context()
    for wrong, correct in [("repo/TDB-main/replay.h", "repo/replay.h"),
                           ("repo/TDB-main/tests/public.cpp", "tests/public.cpp")]:
        args["path"] = wrong
        action = ctrl.next_action(ctx, [])
        assert action["arguments"]["path"] == correct
        assert runner.tools.read_file(correct)["content"]
    history = [HarnessEvent(i, "model_action", action) for i in range(2)]
    assert ctrl.next_action(ctx, history) == action
    args["offset"] = 4000
    assert ctrl.next_action(ctx, history)["arguments"]["offset"] == 4000
    ctx["files"].append("other/public.cpp")
    with pytest.raises(ValueError, match="同名文件"):
        ctrl.next_action(ctx, [])
