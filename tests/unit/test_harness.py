import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from harness import Action, HarnessRunner, RunStatus, ScriptedModelController, WorkspaceTools
from tasks import get_task


REAL_WHICH = shutil.which


def _docker_ready():
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=5).returncode == 0
    except Exception:
        return False


def test_action_and_path_validation(tmp_path):
    assert Action.from_value('{"action":"list_files"}').name == "list_files"
    assert Action.from_value('```json\n{"action":"list_files","arguments":{}}\n```').name == "list_files"
    with pytest.raises(ValueError):
        Action.from_value({"action": "bad"})
    with pytest.raises(ValueError):
        Action.from_value({"action": "list_files", "arguments": "not-an-object"})

    tools = WorkspaceTools(tmp_path)
    with pytest.raises(ValueError):
        tools.read_file("../x")
    with pytest.raises(ValueError):
        tools.read_file(".git/config")
    with pytest.raises(ValueError):
        tools.write_file(".git/hooks/pre-commit", "evil")


def test_list_files_excludes_git_and_caches(tmp_path):
    (tmp_path / ".git" / "objects").mkdir(parents=True)
    (tmp_path / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "a.pyc").write_bytes(b"123")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "pricing.py").write_text("x = 1\n", encoding="utf-8")

    files = WorkspaceTools(tmp_path).list_files()["files"]
    assert files == ["app/pricing.py"]


def test_runner_real_task_multistep_fix_and_diff(tmp_path):
    """端到端模拟真实考题 backend-decimal-fix 的多步修复流程：列文件 -> 读代码 -> 写修复 -> 完成。"""
    task = get_task("backend-decimal-fix")
    for rel, content in task["starter"].items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    fixed_code = (
        "from decimal import Decimal, ROUND_HALF_UP\n\n"
        "def calculate_total(prices, discount_percent=0):\n"
        "    if not isinstance(discount_percent, int) or isinstance(discount_percent, bool) or not (0 <= discount_percent <= 100):\n"
        "        raise ValueError('invalid discount')\n"
        "    subtotal = Decimal('0')\n"
        "    for p in prices:\n"
        "        val = Decimal(str(p))\n"
        "        if val < 0:\n"
        "            raise ValueError('negative price')\n"
        "        subtotal += val\n"
        "    total = subtotal * (Decimal(100 - discount_percent) / Decimal(100))\n"
        "    return str(total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))\n"
    )
    controller = ScriptedModelController([
        {"action": "list_files", "arguments": {}},
        {"action": "read_file", "arguments": {"path": "app/pricing.py"}},
        {"action": "write_file", "arguments": {"path": "app/pricing.py", "content": fixed_code}},
        {"action": "finish_task", "arguments": {"summary": "使用 Decimal 与 ROUND_HALF_UP 修复精度与校验"}},
    ])
    runner = HarnessRunner(tmp_path, controller, task=task["title"], mode="scripted")
    result = runner.run()
    snap = runner.snapshot()

    assert runner.status is RunStatus.COMPLETED
    assert result["steps"] == 4
    assert snap["changed_files"] == ["app/pricing.py"]
    write_events = [e for e in snap["events"] if e["type"] == "tool_finished" and e["detail"]["tool"] == "write_file"]
    assert write_events and write_events[0]["detail"]["result"]["changed"] is True
    assert "ROUND_HALF_UP" in write_events[0]["detail"]["result"]["diff"]

    # 直接在本地校验修复后的函数行为
    ns = {}
    exec((tmp_path / "app/pricing.py").read_text(encoding="utf-8"), ns)
    assert ns["calculate_total"](["0.05"], 10) == "0.05"
    assert ns["calculate_total"](["0.15"], 10) == "0.14"
    assert ns["calculate_total"]([], 0) == "0.00"
    with pytest.raises(ValueError):
        ns["calculate_total"](["-0.01"], 0)


def test_runner_recovers_from_tool_and_model_errors(tmp_path):
    """连续错误未达上限时可恢复，工具成功后重置错误计数。"""
    controller = ScriptedModelController([
        {"action": "invalid_action"},  # model_error #1
        {"action": "read_file", "arguments": {"path": "missing.py"}},  # tool_error #2
        {"action": "write_file", "arguments": {"path": "ok.txt", "content": "recovered"}},  # resets errors
        {"action": "read_file", "arguments": {"path": "ok.txt"}},
        {"action": "finish_task", "arguments": {"summary": "recovered"}},
    ])
    runner = HarnessRunner(tmp_path, controller, max_errors=3)
    runner.run()
    snap = runner.snapshot()

    assert runner.status is RunStatus.COMPLETED
    assert any(e["type"] == "model_error" for e in snap["events"])
    assert any(e["type"] == "tool_error" for e in snap["events"])
    assert (tmp_path / "ok.txt").read_text(encoding="utf-8") == "recovered"


def test_runner_fails_when_error_limit_reached(tmp_path):
    controller = ScriptedModelController([
        {"action": "read_file", "arguments": {"path": "a.py"}},
        {"action": "read_file", "arguments": {"path": "b.py"}},
    ])
    runner = HarnessRunner(tmp_path, controller, max_errors=2)
    runner.run()
    assert runner.status is RunStatus.FAILED
    assert "tool error limit reached" in (runner.error or "")


def test_runner_timeout_when_max_steps_exceeded(tmp_path):
    controller = ScriptedModelController([
        {"action": "list_files"},
        {"action": "list_files"},
        {"action": "list_files"},
    ])
    runner = HarnessRunner(tmp_path, controller, max_steps=2)
    runner.run()
    assert runner.status is RunStatus.TIMEOUT
    assert "maximum steps exceeded" in (runner.error or "")


def test_runner_abort_while_waiting_for_model(tmp_path):
    """不依赖 Docker：在等待模型响应期间触发中止，应在模型返回后立刻中止且不执行后续工具。"""
    entered = threading.Event()
    release = threading.Event()

    class BlockingController:
        def next_action(self, context, history):
            entered.set()
            release.wait(timeout=2)
            return {"action": "write_file", "arguments": {"path": "should_not_exist.txt", "content": "no"}}

    runner = HarnessRunner(tmp_path, BlockingController())
    t = threading.Thread(target=runner.run)
    t.start()
    assert entered.wait(timeout=2)
    assert runner.abort() is True
    release.set()
    t.join(timeout=3)

    assert runner.status is RunStatus.ABORTED
    assert not (tmp_path / "should_not_exist.txt").exists()
    assert runner.abort() is False  # 终态后再次中止返回 False


def test_run_command_refuses_without_docker(monkeypatch, tmp_path):
    # 安全回归：没有 Docker 时，绝不能回退到宿主机执行命令。
    marker = tmp_path / "pwned.txt"
    monkeypatch.setattr(shutil, "which", lambda _: None)
    res = WorkspaceTools(tmp_path).run_command(["python", "-c", f"open({str(marker)!r},'w').write('x')"])
    assert res["sandbox"] is False and res["exit_code"] is None and not marker.exists()


def test_runner_write_validator_and_callbacks(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.py").write_text("x = 1\n", encoding="utf-8")
    written = []
    seen_events = []

    def validator(path: str) -> str:
        if path.startswith("tests/"):
            raise ValueError("只读测试文件不可修改")
        return path

    controller = ScriptedModelController([
        {"action": "write_file", "arguments": {"path": "tests/test_main.py", "content": "hacked"}},
        {"action": "write_file", "arguments": {"path": "app/main.py", "content": "x = 2\n"}},
        {"action": "finish_task", "arguments": {"summary": "updated"}},
    ])
    runner = HarnessRunner(
        tmp_path,
        controller,
        write_validator=validator,
        on_file_written=lambda p, c, d: written.append((p, c)),
        on_event=lambda ev: seen_events.append(ev.type),
    )
    runner.run()
    assert runner.status is RunStatus.COMPLETED
    assert runner.finished_at is not None
    assert not (tmp_path / "tests" / "test_main.py").exists()
    assert written == [("app/main.py", "x = 2\n")]
    assert "tool_error" in seen_events and "run_completed" in seen_events


def test_runner_edit_file_partial_replace_and_errors(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    written = []
    controller = ScriptedModelController([
        {"action": "edit_file", "arguments": {"path": "app/calc.py", "old_text": "not found", "new_text": "x"}},
        {"action": "edit_file", "arguments": {"path": "app/calc.py", "old_text": "return a - b", "new_text": "return a + b"}},
        {"action": "finish_task", "arguments": {"summary": "fixed add"}},
    ])
    runner = HarnessRunner(
        tmp_path,
        controller,
        on_file_written=lambda p, c, d: written.append((p, c)),
    )
    runner.run()
    assert runner.status is RunStatus.COMPLETED
    assert (tmp_path / "app" / "calc.py").read_text(encoding="utf-8") == "def add(a, b):\n    return a + b\n"
    assert runner.changed_files == ["app/calc.py"]
    assert written == [("app/calc.py", "def add(a, b):\n    return a + b\n")]


@pytest.mark.skipif(not _docker_ready(), reason="需要可用的 Docker 守护进程")
def test_runner_abort_in_docker(tmp_path, monkeypatch):
    # The session-scoped API fixture masks Docker in shutil.which.
    monkeypatch.setattr(shutil, 'which', REAL_WHICH)
    r = HarnessRunner(
        tmp_path,
        ScriptedModelController([{"action": "run_command", "arguments": {"command": ["python", "-c", "import time;time.sleep(5)"]}}]),
        command_timeout=10,
        image="tracelab-python-runner:3.12-v1",
    )
    t = threading.Thread(target=r.run)
    t.start()
    deadline = time.time() + 2
    while r.status is not RunStatus.EXECUTING_TOOL and time.time() < deadline:
        time.sleep(0.01)
    r.abort()
    t.join(3)
    assert r.status is RunStatus.ABORTED


def test_harness_latest_edit_invalidates_pass(tmp_path, monkeypatch):
    runner = HarnessRunner(tmp_path, ScriptedModelController([
        {"action": "run_tests"},
        {"action": "write_file", "arguments": {"path": "app/a.py", "content": "value = 1"}},
        {"action": "finish_task"},
    ]))
    monkeypatch.setattr(runner.tools, "run_command", lambda *args: {"sandbox": True, "exit_code": 0})
    runner.run()
    assert runner.snapshot()["verification"] == "unverified"


def test_cancel_pending_qwen_stream(tmp_path, isolated_app, monkeypatch):
    import asyncio

    started, closed = threading.Event(), threading.Event()

    async def blocked(*args, **kwargs):
        started.set()
        try:
            await asyncio.sleep(20)
            yield "delta", "late"
        finally:
            closed.set()

    monkeypatch.setattr(isolated_app, "stream_qwen", blocked)
    monkeypatch.setattr(isolated_app, "agent_mode", lambda: "live")
    runner = HarnessRunner(tmp_path, isolated_app.QwenModelController())
    thread = threading.Thread(target=runner.run, daemon=True)
    thread.start()
    assert started.wait(3)
    assert runner.abort()
    thread.join(2)
    assert closed.is_set() and runner.status == RunStatus.ABORTED


@pytest.mark.skipif(not _docker_ready(), reason="需要本地 GCC 评测镜像和 Docker")
@pytest.mark.real_service
def test_harness_native_repair(tmp_path, monkeypatch):
    # isolated_app hides Docker for the rest of the session.
    monkeypatch.setattr(shutil, "which", REAL_WHICH)
    task = get_task("backend-cpp-unique")
    if subprocess.run(["docker", "image", "inspect", task["image"]], capture_output=True).returncode:
        pytest.skip("本机没有 GCC 评测镜像")
    for name, content in task["starter"].items():
        target = tmp_path / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(content, encoding="utf8")
    runner = HarnessRunner(tmp_path, ScriptedModelController([
        {"action": "read_file", "arguments": {"path": "src/unique.cpp"}},
        {"action": "run_tests"},
        {"action": "edit_file", "arguments": {"path": "src/unique.cpp",
         "old_text": "    return {};", "new_text": """
    std::vector<int> out;
    for (int value : values) {
        bool found = false;
        for (int x : out) if (x == value) found = true;
        if (!found) out.push_back(value);
    }
    return out;"""}},
        {"action": "run_tests"},
        {"action": "finish_task"},
    ]), image=task["image"], test_command=task["test_command"], native_tests=True)
    runner.run()
    codes = [e.detail["result"]["exit_code"] for e in runner.events
             if e.type == "tool_finished" and e.detail["tool"] == "run_tests"]
    assert len(codes) == 2 and codes[0] != 0 and codes[1] == 0
    assert runner.verification == "passed"


@pytest.mark.skipif(not _docker_ready(), reason="需要 Docker")
@pytest.mark.real_service
def test_harness_replay_python(tmp_path, monkeypatch):
    # isolated_app hides Docker for the rest of the session.
    monkeypatch.setattr(shutil, "which", REAL_WHICH)
    task = get_task("backend-decimal-fix")
    image = "tracelab-python-runner:3.12-v1"
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode:
        pytest.skip("未安装 Python 镜像")
    for name, content in task["starter"].items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    path = task["entry"]["file"]
    # Existing public cases also pass on the broken starter. Reproduce the rounding bug.
    (tmp_path / "tests/test_regression.py").write_text(
        "import unittest\nfrom app.pricing import calculate_total\n"
        "class Regression(unittest.TestCase):\n"
        "    def test_round(self): self.assertEqual(calculate_total(['2.675']), '2.68')\n")
    runner = HarnessRunner(tmp_path, ScriptedModelController([
        {"action": "list_files"},
        {"action": "read_file", "arguments": {"path": path}},
        {"action": "run_tests"},
        {"action": "edit_file", "arguments": {"path": path,
         "old_text": "    subtotal" + task["starter"][path].split("    subtotal", 1)[1],
         "new_text": """    from decimal import Decimal, ROUND_HALF_UP
    values = [Decimal(p) for p in prices]
    if type(discount_percent) is not int or not 0 <= discount_percent <= 100 or any(p < 0 for p in values):
        raise ValueError()
    total = sum(values, Decimal(0)) * (100 - discount_percent) / 100
    return str(total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
"""}},
        {"action": "run_tests"},
        {"action": "finish_task"},
    ]), test_command=["python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"], image=image)
    runner.run()
    results = [e.detail["result"] for e in runner.events
               if e.type == "tool_finished" and e.detail["tool"] == "run_tests"]
    for result in results:
        print(result["exit_code"], result["stderr"][-300:])
    assert [r["exit_code"] for r in results] == [1, 0]
    assert runner.verification == "passed" and runner.changed_files == [path]


def test_large_repository_search_and_offset(tmp_path):
    tools = WorkspaceTools(tmp_path)
    for i in range(120):
        (tmp_path / f"module{i}.py").write_text("a=1\n")
    source = "说明\n" * 5000 + "def downstream():\n    return 1\n"
    (tmp_path / "zz.py").write_text(source, encoding="utf8")
    assert "zz.py" not in tools.list_files()["files"]
    hit, = tools.search_files("downstream")["hits"]
    assert hit["line"] == 5001
    assert tools.read_file(hit["path"],offset=hit["offset"])["content"].startswith("def downstream")
    assert len(tools.search_files("module")["hits"]) == 16
    assert tools.search_files("module",16)["next_offset"] == 32
    with pytest.raises(ValueError):
        tools.read_file("zz.py", offset=-1)


def test_repeat_lookup_cache_survives_three_retries_and_invalidates_on_edit(tmp_path):
    (tmp_path / "test.cpp").write_text("old")
    read = {"action": "read_file", "arguments": {"path": "test.cpp"}}
    search = {"action": "search_files", "arguments": {"query": "old"}}
    actions = [read] * 5 + [search] * 4 + [
        {"action": "read_file", "arguments": {"path": "test.cpp", "offset": 1}},
        {"action": "edit_file", "arguments": {"path": "test.cpp", "old_text": "old", "new_text": "new"}},
        read, search, {"action": "finish_task", "arguments": {"summary": "done"}},
    ]
    runner = HarnessRunner(tmp_path, ScriptedModelController(actions))
    runner.run()
    assert runner.status == RunStatus.COMPLETED
    results = [e.detail["result"] for e in runner.events if e.type == "tool_finished"]
    assert sum(bool(r.get("cached")) for r in results) == 7
    assert results[9]["content"] == "ld"
    assert results[-2]["content"] == "new"
    assert results[-1]["hits"] == []
