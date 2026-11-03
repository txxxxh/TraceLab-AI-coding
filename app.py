"""AI Coding interview MVP. Run: uvicorn app:app --reload --port 8000.

Educational demo: no authentication, no multi-tenant isolation. Do NOT deploy publicly.
"""
import ast
import difflib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from dotenv import load_dotenv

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
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

STARTER = '''"""订单总价计算：请修复边界条件中的精度错误。"""


def calculate_total(prices, discount_percent=0):
    """返回带两位小数的金额字符串，例如 '12.30'。"""
    subtotal = sum(float(p) for p in prices)
    total = subtotal * (1 - discount_percent / 100)
    return f"{round(total, 2):.2f}"
'''
README = '''# 小型电商结算模块

你需要修复 `app/pricing.py` 中的 `calculate_total`。

要求：
1. `prices` 是由非负金额字符串组成的列表，如 `["19.99", "5.01"]`。
2. `discount_percent` 是 0 到 100（含）的整数折扣百分比。
3. 先求小计再打折，最终金额按十进制 `ROUND_HALF_UP` 规则保留两位小数。
4. 返回字符串，固定保留两位小数，例如 `"0.00"`。
5. 非法折扣或负金额应抛出 `ValueError`；空列表返回 `"0.00"`。

建议：先运行已有测试复现问题，再考虑浮点数精度与输入校验。
'''
VISIBLE_TESTS = '''import unittest
from app.pricing import calculate_total


class PricingExamples(unittest.TestCase):
    def test_ordinary_discount(self):
        self.assertEqual(calculate_total(["19.99", "5.01"], 20), "20.00")

    def test_empty_order(self):
        self.assertEqual(calculate_total([], 0), "0.00")

    def test_half_up(self):
        self.assertEqual(calculate_total(["0.05"], 10), "0.05")


if __name__ == "__main__":
    unittest.main()
'''
HIDDEN_TESTS = '''import unittest
from app.pricing import calculate_total


class PricingHidden(unittest.TestCase):
    def test_no_discount(self):
        self.assertEqual(calculate_total(["0.10", "0.20"]), "0.30")

    def test_half_up_two(self):
        self.assertEqual(calculate_total(["0.15"], 10), "0.14")

    def test_full_discount(self):
        self.assertEqual(calculate_total(["99.99"], 100), "0.00")

    def test_zero_percent(self):
        self.assertEqual(calculate_total(["12.30"], 0), "12.30")

    def test_invalid_discount(self):
        with self.assertRaises(ValueError):
            calculate_total(["1.00"], 101)
        with self.assertRaises(ValueError):
            calculate_total(["1.00"], -1)

    def test_negative_price(self):
        with self.assertRaises(ValueError):
            calculate_total(["-0.01"], 0)

    def test_big_decimal(self):
        self.assertEqual(calculate_total(["1000000000.01", "0.01"]), "1000000000.02")


if __name__ == "__main__":
    unittest.main()
'''
TASK = {
    "id": "engineer-pricing",
    "role": "Applied Engineer",
    "title": "修复订单结算中的精度 Bug",
    "level": "初级 · 跨文件阅读 / Bug 修复",
    "duration_minutes": 60,
    "description": "你接手了一个小型电商订单结算模块。当前代码在折扣、四舍五入和异常输入时表现不可靠。请阅读需求与测试，定位问题并修复实现。",
    "checklist": ["复现至少一个失败用例", "分析问题根因并记录", "修改 app/pricing.py", "重新执行测试验证修复", "提交代码与结论"],
    "files": ["README.md", "app/pricing.py", "tests/test_pricing.py"],
    "editable": ["app/pricing.py"],
}
BASE_FILES = {"README.md": README, "app/pricing.py": STARTER, "tests/test_pricing.py": VISIBLE_TESTS}
app = FastAPI(title="TraceLab - AI Coding Exam MVP", version="0.2.0")
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def setup_db():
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


setup_db()


def event(conn, sid, kind, detail):
    conn.execute("INSERT INTO events (session_id,at,type,detail) VALUES(?,?,?,?)",
                 (sid, now(), kind, json.dumps(detail, ensure_ascii=False)))


def row_or_404(sid):
    with db() as conn:
        r = conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    if not r:
        raise HTTPException(404, "考试会话不存在")
    return r


def require_active(r):
    if r["status"] != "active":
        raise HTTPException(409, "考试尚未开始或已经结束")
    started_at = r["joined_at"] or r["created_at"]
    elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(started_at)).total_seconds()
    if elapsed >= r["duration_minutes"] * 60:
        raise HTTPException(409, "考试时间已结束，请提交答卷")


def timeline(sid):
    with db() as conn:
        rows = conn.execute("SELECT id,at,type,detail FROM events WHERE session_id=? ORDER BY id", (sid,)).fetchall()
    return [{"id": r["id"], "at": r["at"], "type": r["type"], "detail": json.loads(r["detail"])} for r in rows]


def session_view(sid):
    r = row_or_404(sid)
    files = json.loads(r["files"])
    edits = difflib.unified_diff(STARTER.splitlines(), files["app/pricing.py"].splitlines(),
                                 fromfile="original/app/pricing.py", tofile="current/app/pricing.py", lineterm="")
    events = timeline(sid)
    ai_used = sum(1 for item in events if item["type"] == "agent_prompt")
    return {
        "id": sid, "candidate_name": r["candidate_name"], "task": TASK,
        "exam_code": r["exam_code"], "status": r["status"], "created_at": r["created_at"],
        "started_at": r["joined_at"] or r["created_at"],
        "duration_minutes": r["duration_minutes"], "ai_limit": r["ai_limit"], "ai_used": ai_used,
        "files": files, "notes": r["notes"],
        "last_result": json.loads(r["last_result"]) if r["last_result"] else None,
        "submission": json.loads(r["submission"]) if r["submission"] else None,
        "diff": "\n".join(edits), "events": events,
        "agent_mode": agent_mode(),
        "agent_model": llm_settings()["model"] if agent_mode() == "live" else None,
        "docker_available": bool(shutil.which("docker")),
    }


class SaveFile(BaseModel):
    path: str
    content: str = Field(max_length=100_000)


class Notes(BaseModel):
    text: str = Field(max_length=10_000)


class AgentPrompt(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)


class CreateSession(BaseModel):
    candidate_name: str = Field(default="未命名候选人", min_length=1, max_length=60)


class CreateExam(BaseModel):
    task_id: str = Field(default=TASK["id"], min_length=1, max_length=80)
    duration_minutes: int = Field(default=60, ge=5, le=480)
    ai_limit: int = Field(default=10, ge=0, le=100)


class JoinExam(BaseModel):
    exam_code: str = Field(min_length=4, max_length=12)
    candidate_name: str = Field(min_length=1, max_length=60)


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/examiner")
def examiner_index():
    return FileResponse(ROOT / "static" / "examiner.html")


@app.get("/api/health")
def health():
    return {"ok": True, "docker_available": bool(shutil.which("docker")),
            "agent_mode": agent_mode(),
            "agent_model": llm_settings()["model"] if agent_mode() == "live" else None}


@app.get("/api/tasks")
def tasks():
    return [TASK]


@app.get("/api/sessions")
def list_sessions():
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


def new_exam_code(conn):
    for _ in range(10):
        code = uuid.uuid4().hex[:6].upper()
        if not conn.execute("SELECT 1 FROM sessions WHERE exam_code=?", (code,)).fetchone():
            return code
    raise HTTPException(500, "无法生成考试码，请重试")


@app.post("/api/exams")
def create_exam(data: CreateExam):
    if data.task_id != TASK["id"]:
        raise HTTPException(400, "题库中不存在该题目")
    sid = str(uuid.uuid4())
    with db() as conn:
        code = new_exam_code(conn)
        conn.execute("""INSERT INTO sessions
            (id,task_id,created_at,status,files,notes,last_result,submission,candidate_name,
             exam_code,duration_minutes,ai_limit,joined_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, data.task_id, now(), "waiting", json.dumps(BASE_FILES, ensure_ascii=False), "", None, None,
             "等待候选人", code, data.duration_minutes, data.ai_limit, None))
        event(conn, sid, "exam_created", {"task_id": data.task_id, "duration_minutes": data.duration_minutes,
                                           "ai_limit": data.ai_limit, "exam_code": code})
    return session_view(sid)


@app.post("/api/exams/join")
def join_exam(data: JoinExam):
    code = data.exam_code.strip().upper()
    name = data.candidate_name.strip()
    if not name:
        raise HTTPException(422, "请填写候选人姓名")
    with db() as conn:
        r = conn.execute("SELECT * FROM sessions WHERE exam_code=? AND status='waiting' ORDER BY created_at LIMIT 1", (code,)).fetchone()
        if not r:
            raise HTTPException(404, "考试码不存在，请联系考官确认")
        started_at = now()
        sid = str(uuid.uuid4())
        conn.execute("""INSERT INTO sessions
            (id,task_id,created_at,status,files,notes,last_result,submission,candidate_name,
             exam_code,duration_minutes,ai_limit,joined_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, r["task_id"], started_at, "active", r["files"], "", None, None,
             name, r["exam_code"], r["duration_minutes"], r["ai_limit"], started_at))
        event(conn, sid, "exam_started", {"title": TASK["title"], "candidate_name": name,
                                           "exam_template_id": r["id"]})
    return session_view(sid)


@app.post("/api/sessions")
def create_session(data: CreateSession | None = None):
    sid = str(uuid.uuid4())
    candidate_name = (data.candidate_name if data else "未命名候选人").strip() or "未命名候选人"
    with db() as conn:
        conn.execute("""INSERT INTO sessions
            (id,task_id,created_at,status,files,notes,last_result,submission,candidate_name,
             duration_minutes,ai_limit,joined_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, TASK["id"], now(), "active", json.dumps(BASE_FILES, ensure_ascii=False), "", None, None,
             candidate_name, 60, 10, now()))
        event(conn, sid, "exam_started", {"title": TASK["title"], "candidate_name": candidate_name})
    return session_view(sid)


@app.get("/api/sessions/{sid}")
def read_session(sid: str):
    return session_view(sid)


@app.put("/api/sessions/{sid}/file")
def save_file(sid: str, data: SaveFile):
    r = row_or_404(sid)
    require_active(r)
    if data.path not in TASK["editable"]:
        raise HTTPException(403, "该文件只读")
    files = json.loads(r["files"])
    old = files[data.path]
    if old != data.content:
        files[data.path] = data.content
        diff = list(difflib.unified_diff(old.splitlines(), data.content.splitlines(), lineterm=""))
        added = sum(1 for x in diff if x.startswith("+") and not x.startswith("+++"))
        removed = sum(1 for x in diff if x.startswith("-") and not x.startswith("---"))
        with db() as conn:
            conn.execute("UPDATE sessions SET files=? WHERE id=?", (json.dumps(files, ensure_ascii=False), sid))
            event(conn, sid, "code_edited", {"path": data.path, "added": added,
                                             "removed": removed, "diff": "\n".join(diff)[:6000]})
    return {"ok": True}


@app.put("/api/sessions/{sid}/notes")
def save_notes(sid: str, data: Notes):
    r = row_or_404(sid)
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


async def live_agent_reply(prompt, code, notes):
    messages = [
        {"role": "system", "content": (
            "你是 AI Coding 考试中的编程助手，擅长 Python 调试与代码理解。"
            "根据题目和候选人的当前代码回答问题，帮助形成假设、提出验证策略。"
            "不会自动执行测试、修改文件或访问候选人本地文件系统。"
            "不能声称已经执行未执行的代码。用中文简洁回答。")},
        {"role": "user", "content": f"题目要求:\n{README[:2200]}\n当前代码:\n{code[:12000]}\n候选人分析:\n{notes[:1000]}\n问题:\n{prompt}"},
    ]
    return await call_qwen(messages)


@app.post("/api/llm/check")
async def check_llm_connection():
    """Small paid live API call to verify key, endpoint and model."""
    if agent_mode() != "live":
        raise HTTPException(400, "尚未配置 API Key：请编辑根目录 .env，并重启后再检测。")
    _, usage = await call_qwen([{"role": "user", "content": "请只回复：连接成功"}], max_tokens=24)
    return {"ok": True, "model": llm_settings()["model"], "usage": usage}


@app.post("/api/sessions/{sid}/agent")
async def ask_agent(sid: str, data: AgentPrompt):
    r = row_or_404(sid)
    require_active(r)
    used = sum(1 for item in timeline(sid) if item["type"] == "agent_prompt")
    if used >= r["ai_limit"]:
        raise HTTPException(429, f"AI 使用次数已达到考官设置的上限（{r['ai_limit']} 次）")
    files = json.loads(r["files"])
    mode = agent_mode()
    # Record prompt before calling provider, including failures, for accountability.
    with db() as conn:
        event(conn, sid, "agent_prompt", {"prompt": data.prompt, "mode": mode})
    if mode == "live":
        answer, usage = await live_agent_reply(data.prompt, files["app/pricing.py"], r["notes"])
    else:
        answer, usage = demo_agent_reply(data.prompt), {}
    with db() as conn:
        event(conn, sid, "agent_reply", {"answer": answer, "mode": mode,
                                         "model": llm_settings()["model"] if mode == "live" else None,
                                         "usage": usage})
    return {"answer": answer, "mode": mode,
            "model": llm_settings()["model"] if mode == "live" else None,
            "usage": usage}


def structural_check(code):
    """Syntax-only check; never executes untrusted candidate code."""
    try:
        tree = ast.parse(code)
    except SyntaxError as ex:
        return {"status": "syntax_error", "summary": f"语法错误：第 {ex.lineno} 行 - {ex.msg}", "passed": None, "total": None, "output": ""}
    funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "calculate_total"]
    if not funcs:
        return {"status": "structural", "summary": "结构校验：找不到 calculate_total 函数。未执行测试。", "passed": None, "total": None, "output": ""}
    return {"status": "structural", "summary": "语法与入口函数检查通过。但 Docker 不可用，未实际运行任何测试。", "passed": None, "total": None, "output": ""}


def isolated_tests(code):
    check = structural_check(code)
    if check["status"] == "syntax_error":
        return check
    if not shutil.which("docker"):
        return structural_check(code)
    with tempfile.TemporaryDirectory(prefix="tracelab-run-") as folder:
        work = Path(folder)
        work.chmod(0o755)  # unprivileged uid needs traversal permission
        (work / "app").mkdir()
        (work / "tests").mkdir()
        (work / "app" / "__init__.py").write_text("", encoding="utf-8")
        (work / "app" / "pricing.py").write_text(code, encoding="utf-8")
        (work / "tests" / "test_examples.py").write_text(VISIBLE_TESTS, encoding="utf-8")
        (work / "tests" / "test_hidden.py").write_text(HIDDEN_TESTS, encoding="utf-8")
        # IMPORTANT: no host subprocess of candidate code. Container requires local Docker daemon.
        cmd = ["docker", "run", "--rm", "--pull=never", "--network=none",
               "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--memory=128m", "--memory-swap=128m", "--cpus=0.5", "--pids-limit=64",
               "--user=65534:65534", "--tmpfs=/tmp:rw,nosuid,noexec,size=16m",
               "--mount", f"type=bind,src={work},dst=/workspace,readonly",
               "--workdir", "/workspace", "-e", "PYTHONDONTWRITEBYTECODE=1",
               "python:3.12-slim", "python", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]
        start = time.monotonic()
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=18, check=False)
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "summary": "执行超时（18 秒）", "passed": 0, "total": 10, "output": ""}
        except OSError:
            return structural_check(code)
        output = (p.stdout + "\n" + p.stderr)[-9000:]
        # Match unittest summary, where failure and error are not part of OK.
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
            return {"status": "runner_error", "summary": "Docker 启动失败或测试无法执行，请先拉取 python:3.12-slim 镜像。", "passed": None, "total": None, "output": output}
        return {"status": "passed" if p.returncode == 0 else "failed",
                "summary": f"{passed}/{total} 项测试通过 · {time.monotonic()-start:.1f}s",
                "passed": passed, "total": total, "output": output}


@app.post("/api/sessions/{sid}/tests")
def run_tests(sid: str):
    r = row_or_404(sid)
    require_active(r)
    files = json.loads(r["files"])
    result = isolated_tests(files["app/pricing.py"])
    result["at"] = now()
    with db() as conn:
        conn.execute("UPDATE sessions SET last_result=? WHERE id=?", (json.dumps(result, ensure_ascii=False), sid))
        event(conn, sid, "tests_ran", {"status": result["status"], "passed": result["passed"],
                                       "total": result["total"], "summary": result["summary"]})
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
def submit(sid: str):
    r = row_or_404(sid)
    if r["status"] == "submitted":
        return session_view(sid)
    events = timeline(sid)
    result = json.loads(r["last_result"]) if r["last_result"] else None
    score = score_session(events, result, r["notes"])
    submission = {"at": now(), "score": score}
    with db() as conn:
        conn.execute("UPDATE sessions SET status=?,submission=? WHERE id=?",
                     ("submitted", json.dumps(submission, ensure_ascii=False), sid))
        event(conn, sid, "exam_submitted", {"auto_subtotal": score["auto_subtotal"]})
    return session_view(sid)
