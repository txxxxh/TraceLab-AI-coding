"""Self-owned coding harness: structured model actions executed in an isolated workspace."""
from __future__ import annotations

import difflib
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Protocol

import expert_runtime


class RunStatus(str, Enum):
    CREATED = "created"
    RUNNING = "running"
    WAITING_MODEL = "waiting_model"
    EXECUTING_TOOL = "executing_tool"
    COMPLETED = "completed"
    FAILED = "failed"
    ABORTED = "aborted"
    TIMEOUT = "timeout"


TERMINAL_STATES = {
    RunStatus.COMPLETED,
    RunStatus.FAILED,
    RunStatus.ABORTED,
    RunStatus.TIMEOUT,
}
ALLOWED_ACTIONS = {
    "list_files",
    "search_files",
    "read_file",
    "edit_file",
    "write_file",
    "run_command",
    "run_tests",
    "finish_task",
}
IGNORED_DIR_NAMES = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"}


@dataclass(frozen=True)
class Action:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_value(cls, value: Any) -> "Action":
        if isinstance(value, str):
            value = json.loads(value.strip().strip("`").removeprefix("json").strip())
        if not isinstance(value, dict) or not isinstance(value.get("action"), str):
            raise ValueError("model action must contain an action string")
        name = value["action"].strip()
        if name not in ALLOWED_ACTIONS:
            raise ValueError(f"unsupported action: {name}")
        args = value.get("arguments", {})
        if not isinstance(args, dict):
            raise ValueError("action arguments must be an object")
        return cls(name, args)


@dataclass(frozen=True)
class HarnessEvent:
    sequence: int
    type: str
    detail: dict[str, Any]
    at: float = field(default_factory=time.time)


class ModelController(Protocol):
    def next_action(self, context: dict[str, Any], history: list[HarnessEvent]) -> Any: ...


class WorkspaceTools:
    def __init__(
        self,
        root: str | Path,
        stop_event: threading.Event | None = None,
        image: str | None = None,
        native_tests: bool = False,
        project: tuple | None = None,
        write_validator: Callable[[str], str] | None = None,
        on_file_written: Callable[[str, str, str], None] | None = None,
    ):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.stop_event = stop_event or threading.Event()
        self.image = image or os.environ.get("PYTHON_RUNNER_IMAGE") or "python:3.12-slim"
        self.native_tests = native_tests
        self.project = project
        self.write_validator = write_validator
        self.on_file_written = on_file_written

    def _path(self, value: Any) -> Path:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("path is required")
        path = (self.root / value).resolve()
        try:
            rel = path.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("path escapes workspace") from exc
        if any(part == ".git" for part in rel.parts):
            raise ValueError("access to .git is forbidden")
        return path

    def list_files(self, limit: int = 100) -> dict[str, Any]:
        files: list[str] = []
        for p in self.root.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(self.root)
            if any(part in IGNORED_DIR_NAMES for part in rel.parts):
                continue
            files.append(rel.as_posix())
        files.sort()
        return {"files": files[: max(1, min(limit, 500))]}

    def search_files(self, query: str, offset: int = 0):
        if not isinstance(query, str) or not query.strip() or len(query)>200:
            raise ValueError("请输入 1 至 200 个字符的搜索词")
        if not isinstance(offset,int) or offset < 0:
            raise ValueError("offset 必须为非负整数")
        query = query.casefold()
        hits = []
        skipped = 0
        for path in self.list_files(500)["files"]:
            file = self._path(path)
            if file.stat().st_size > 500_000:
                continue
            try:
                text = file.read_text(encoding="utf8")
            except UnicodeDecodeError:
                continue
            pos = 0
            for n,line in enumerate([path, *text.splitlines(keepends=True)]):
                index = line.casefold().find(query)
                if index >= 0:
                    if skipped < offset:
                        skipped += 1
                    elif len(hits) == 16:
                        return {"hits":hits,"next_offset":offset+len(hits)}
                    else:
                        hits.append({"path":path,"line":n,"offset":pos,
                                     "snippet":line[max(index-50,0):index+120].strip()})
                if n:
                    pos += len(line)
        return {"hits":hits,"next_offset":None}

    def read_file(self, path: str, max_chars: int = 12000, offset: int = 0) -> dict[str, Any]:
        target = self._path(path)
        if not target.is_file():
            raise FileNotFoundError(path)
        if not isinstance(offset,int) or offset<0 or not isinstance(max_chars,int) or max_chars<=0:
            raise ValueError("invalid read range")
        if target.stat().st_size > 500_000 or target.suffix.lower() in {".pth",".png",".jpeg",".xlsx"}:
            raise ValueError("大型资源或二进制文件请用终端按需查看")
        text = target.read_text(encoding="utf-8", errors="replace")
        end = offset + min(12000,max_chars)
        return {"path":path,"offset":offset,"content":text[offset:end],
                "truncated":end<len(text),"next_offset":end if end<len(text) else None}

    def write_file(self, path: str, content: str) -> dict[str, Any]:
        if not isinstance(content, str):
            raise ValueError("content must be a string")
        if self.write_validator is not None:
            path = self.write_validator(path)
        target = self._path(path)
        existed = target.exists()
        old = target.read_text(encoding="utf-8", errors="replace") if existed else ""
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        diff_lines = list(difflib.unified_diff(old.splitlines(), content.splitlines(), fromfile=path, tofile=path, lineterm=""))
        diff = "\n".join(diff_lines)
        added = sum(1 for line in diff_lines if line.startswith("+") and not line.startswith("+++"))
        removed = sum(1 for line in diff_lines if line.startswith("-") and not line.startswith("---"))
        changed = (not existed) or (old != content)
        if changed and self.on_file_written is not None:
            try:
                self.on_file_written(path, content, diff)
            except Exception:
                # A rejected save must not appear successful in the next tool call.
                if existed:
                    target.write_text(old, encoding="utf-8")
                else:
                    target.unlink(missing_ok=True)
                raise
        return {
            "path": path,
            "changed": changed,
            "created": not existed,
            "added": added,
            "removed": removed,
            "diff": diff[:12000],
        }

    def edit_file(self, path: str, old_text: str, new_text: str) -> dict[str, Any]:
        if not isinstance(old_text, str) or not old_text:
            raise ValueError("old_text must be a non-empty string")
        if not isinstance(new_text, str):
            raise ValueError("new_text must be a string")
        if self.write_validator is not None:
            path = self.write_validator(path)
        target = self._path(path)
        if not target.is_file():
            raise FileNotFoundError(path)
        current = target.read_text(encoding="utf-8", errors="replace")
        count = current.count(old_text)
        if count == 0:
            raise ValueError(f"在 {path} 中未找到要替换的 old_text，请先 read_file 确认精确内容")
        if count > 1:
            raise ValueError(f"old_text 在 {path} 中出现了 {count} 次，请补充更多上下文使其唯一")
        updated = current.replace(old_text, new_text, 1)
        return self.write_file(path, updated)

    def run_command(self, command: list[str], timeout: int = 30, max_output: int = 12000) -> dict[str, Any]:
        if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
            raise ValueError("command must be a non-empty list of strings")
        if self.stop_event.is_set():
            raise InterruptedError("run aborted")
        if not shutil.which("docker"):
            # 安全底线：不可信命令绝不回退到宿主机执行。
            return {
                "command": command,
                "exit_code": None,
                "timed_out": False,
                "sandbox": False,
                "stdout": "",
                "stderr": "Docker 不可用，出于安全原因未在宿主机执行命令。",
            }
        self.root.chmod(0o755)  # 容器内非特权 uid 需要目录可遍历
        if not isinstance(timeout, (int, float)) or not 0 < timeout <= (180 if self.project else 30):
            timeout = 180 if self.project else 30
        name = f"tracelab-harness-{uuid.uuid4().hex}"
        cmd = [
            "docker", "run", "--rm", "--name", name, "--pull=never", "--network=none",
            "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            *expert_runtime.sandbox_limits(self.project, "/tmp:rw,nosuid,exec,size=16m" if self.native_tests
                                           else "/tmp:rw,nosuid,noexec,size=16m"),
            "--user=65534:65534",
            "--mount", f"type=bind,src={self.root},dst=/workspace,readonly",
            "--workdir", "/workspace", "-e", "PYTHONDONTWRITEBYTECODE=1",
            self.image, *command,
        ]
        process = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
        )
        output: dict[str, str] = {}

        def _drain() -> None:
            out, err = process.communicate()
            output["stdout"] = out
            output["stderr"] = err

        reader = threading.Thread(target=_drain, daemon=True)
        reader.start()
        started = time.monotonic()
        try:
            while reader.is_alive():
                if self.stop_event.is_set():
                    self._kill_container(name)
                    raise InterruptedError("run aborted")
                if time.monotonic() - started >= timeout:
                    self._kill_container(name)
                    reader.join(timeout=2)
                    out = output.get("stdout", "")
                    err = output.get("stderr", "")
                    return {
                        "command": command,
                        "exit_code": None,
                        "timed_out": True,
                        "sandbox": True,
                        "stdout": out[-max_output:],
                        "stderr": err[-max_output:],
                    }
                time.sleep(0.02)
        except InterruptedError:
            reader.join(timeout=2)
            raise
        out = output.get("stdout", "")
        err = output.get("stderr", "")
        return {
            "command": command,
            "exit_code": process.returncode,
            "timed_out": False,
            "sandbox": True,
            "stdout": out[-max_output:],
            "stderr": err[-max_output:],
        }

    def _kill_container(self, name: str) -> None:
        try:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass


class ScriptedModelController:
    def __init__(self, actions: list[Any]):
        self.actions = list(actions)
        self.index = 0

    def next_action(self, context: dict[str, Any], history: list[HarnessEvent]) -> Any:
        if self.index >= len(self.actions):
            return {"action": "finish_task", "arguments": {"summary": "script completed"}}
        value = self.actions[self.index]
        self.index += 1
        return value


class HarnessRunner:
    def __init__(
        self,
        workspace: str | Path,
        controller: ModelController,
        *,
        task: str = "",
        mode: str = "scripted",
        max_steps: int = 20,
        command_timeout: int = 30,
        test_command: list[str] | None = None,
        max_errors: int = 3,
        image: str | None = None,
        native_tests: bool = False,
        project: tuple | None = None,
        write_validator: Callable[[str], str] | None = None,
        on_file_written: Callable[[str, str, str], None] | None = None,
        on_event: Callable[[HarnessEvent], None] | None = None,
    ):
        self.run_id = str(uuid.uuid4())
        self.workspace = Path(workspace)
        self.controller = controller
        self.task = task
        self.mode = mode
        self.max_steps = max_steps
        self.command_timeout = 180 if project else command_timeout
        self.test_command = test_command or ["python", "-m", "pytest", "-q"]
        self.max_errors = max_errors
        self.status = RunStatus.CREATED
        self.error: str | None = None
        self.result: dict[str, Any] | None = None
        self.score: dict[str, Any] | None = None
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.current_step = 0
        self.changed_files: list[str] = []
        self.events: list[HarnessEvent] = []
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self.verification = "not_run"
        if hasattr(controller, "bind_stop_event"):
            controller.bind_stop_event(self._stop_event)
        self._on_event = on_event
        self.tools = WorkspaceTools(
            self.workspace,
            self._stop_event,
            image=image,
            native_tests=native_tests,
            project=project,
            write_validator=write_validator,
            on_file_written=on_file_written,
        )

    def emit(self, kind: str, detail: dict[str, Any]) -> None:
        with self._lock:
            ev = HarnessEvent(len(self.events) + 1, kind, detail)
            self.events.append(ev)
        if self._on_event is not None:
            self._on_event(ev)

    def abort(self) -> bool:
        with self._lock:
            if self.status in TERMINAL_STATES:
                return False
            self._stop_event.set()
            self.emit("abort_requested", {})
            return True

    def context(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "workspace": str(self.workspace),
            "files": self.tools.list_files(500)["files"],
            "remaining": self.max_steps - self.current_step + 1,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "run_id": self.run_id,
                "mode": self.mode,
                "task": self.task,
                "status": self.status.value,
                "step": self.current_step,
                "max_steps": self.max_steps,
                "error": self.error,
                "result": self.result,
                "score": self.score,
                "verification": self.verification,
                "changed_files": list(self.changed_files),
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "events": [
                    {"sequence": e.sequence, "type": e.type, "detail": e.detail, "at": e.at}
                    for e in self.events
                ],
            }

    def execute(self, action: Action) -> dict[str, Any]:
        args = action.arguments
        if action.name == "list_files":
            return self.tools.list_files(args.get("limit", 100))
        if action.name == "search_files":
            return self.tools.search_files(args.get("query",""),args.get("offset",0))
        if action.name == "read_file":
            return self.tools.read_file(args.get("path", ""), args.get("max_chars", 4000),args.get("offset",0))
        if action.name == "edit_file":
            res = self.tools.edit_file(
                args.get("path", ""),
                args.get("old_text", ""),
                args.get("new_text", ""),
            )
            if res.get("changed") and res["path"] not in self.changed_files:
                self.changed_files.append(res["path"])
            return res
        if action.name == "write_file":
            res = self.tools.write_file(args.get("path", ""), args.get("content", ""))
            if res.get("changed") and res["path"] not in self.changed_files:
                self.changed_files.append(res["path"])
            return res
        if action.name == "run_command":
            return self.tools.run_command(args.get("command", []), args.get("timeout", self.command_timeout))
        if action.name == "run_tests":
            return self.tools.run_command(self.test_command, args.get("timeout", self.command_timeout))
        return {"summary": args.get("summary", "completed")}

    def run(self) -> dict[str, Any]:
        self.started_at = time.time()
        self.status = RunStatus.RUNNING
        self.emit("run_started", {"run_id": self.run_id, "task": self.task, "mode": self.mode})
        errors = 0
        lookups = {}
        try:
            for step in range(1, self.max_steps + 1):
                self.current_step = step
                if self._stop_event.is_set():
                    raise InterruptedError("run aborted")

                self.status = RunStatus.WAITING_MODEL
                self.emit("model_request", {"step": step})
                try:
                    raw_action = self.controller.next_action(self.context(), list(self.events))
                    if self._stop_event.is_set():
                        raise InterruptedError("run aborted")
                    action = Action.from_value(raw_action)
                except InterruptedError:
                    raise
                except ValueError as exc:
                    errors += 1
                    self.emit("model_error", {"step": step, "error": str(exc)})
                    if errors >= self.max_errors:
                        raise RuntimeError(f"model error limit reached: {exc}") from exc
                    continue

                self.emit("model_action", {"step": step, "action": action.name, "arguments": action.arguments})
                if action.name == "finish_task":
                    self.result = {
                        "summary": action.arguments.get("summary", "completed"),
                        "steps": step,
                        "changed_files": list(self.changed_files),
                    }
                    self.status = RunStatus.COMPLETED
                    self.emit("run_completed", self.result)
                    return self.result

                self.status = RunStatus.EXECUTING_TOOL
                self.emit("tool_started", {"step": step, "tool": action.name})
                try:
                    if action.name == "run_tests":
                        self.verification = "unavailable"
                    # The run owns a private workspace. Commands can mutate it even on failure.
                    if action.name in ("edit_file", "write_file", "run_tests", "run_command"):
                        lookups.clear()
                    if action.name in ("read_file", "search_files"):
                        args = action.arguments
                        key = (action.name, repr(args.get("offset", 0)),
                               repr(args.get("path" if action.name == "read_file" else "query")),
                               repr(args.get("max_chars", 4000)) if action.name == "read_file" else "")
                        if key in lookups:
                            tool_result = {**lookups[key], "cached": True}
                        else:
                            tool_result = self.execute(action)
                            lookups[key] = tool_result
                    else:
                        tool_result = self.execute(action)
                    if action.name in ("edit_file", "write_file") and tool_result.get("changed"):
                        self.verification = "unverified"
                    elif action.name == "run_tests":
                        code = tool_result.get("exit_code")
                        if tool_result.get("timed_out"):
                            self.verification = "timeout"
                        elif tool_result.get("sandbox") and code not in (None, 125, 126, 127):
                            self.verification = "passed" if code == 0 else "failed"
                    self.emit("tool_finished", {"step": step, "tool": action.name, "result": tool_result})
                    errors = 0
                except InterruptedError:
                    raise
                except Exception as exc:
                    errors += 1
                    self.emit("tool_error", {"step": step, "tool": action.name, "error": str(exc)})
                    if errors >= self.max_errors:
                        raise RuntimeError(f"tool error limit reached: {exc}") from exc

            self.status = RunStatus.TIMEOUT
            self.error = f"maximum steps exceeded ({self.max_steps})"
            self.emit("run_timeout", {"error": self.error})
        except InterruptedError:
            self.status = RunStatus.ABORTED
            self.error = "run aborted"
            self.emit("run_aborted", {"error": self.error})
        except Exception as exc:
            self.status = RunStatus.FAILED
            self.error = str(exc)
            self.emit("run_failed", {"error": self.error})
        finally:
            self.finished_at = time.time()
        return {"status": self.status.value, "error": self.error, "steps": self.current_step}
