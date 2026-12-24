"""Site-wide model profiles. Only the server resolves a profile into credentials."""
import base64
import hashlib
import hmac
import json
import math
import os
import re
import time
import uuid
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse


CAMPUS = {
    "name": "清华 DeepSeek",
    "base_url": "https://madmodel.cs.tsinghua.edu.cn/v1",
    "model": "DeepSeek-V4.1-Flash",
    "temperature": 0.6,
    "repetition_penalty": 1.2,
}


def permitted(user):
    ids = os.getenv("LLM_ADMIN_IDS", "").split(",")
    return user["role"] == "examiner" and user["id"] in {s.strip() for s in ids if s.strip()}


def normalize_url(value):
    url = value.strip().rstrip("/").removesuffix("/chat/completions").rstrip("/")
    try:
        parts = urlsplit(url)
        valid = (parts.scheme == "https" and parts.hostname and parts.username is None
                 and not parts.query and not parts.fragment and parts.port != 0
                 and not re.search(r"[\s\\?#\x00-\x1f]", url) and len(url) <= 500)
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(422, "请填写 HTTPS API 地址，不要包含登录信息、查询参数或片段。")
    return url


def request_options(config, messages, max_tokens, stream, json_mode):
    campus = config["base_url"] == CAMPUS["base_url"]
    temperature = config.get("temperature")
    if temperature is None:
        temperature = 0.2 if json_mode and not stream else 0.3
    payload = dict(model=config["model"], messages=messages, temperature=temperature,
                   max_tokens=max_tokens, stream=stream)
    if config.get("repetition_penalty") is not None:
        payload["repetition_penalty"] = config["repetition_penalty"]
    if stream and not campus:
        payload["stream_options"] = {"include_usage": True}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    return payload, not campus


def _number(payload, key, minimum, maximum):
    value = payload.get(key)
    if value is None or value == "":
        return None
    if type(value) not in (int, float) or not minimum <= value <= maximum or not math.isfinite(value):
        raise HTTPException(422, f"{key} 需要在 {minimum} 到 {maximum} 之间。")
    return value


def _text(data, key, limit):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise HTTPException(422, "配置字段类型或长度无效。")
    return value.strip()


class Profiles:
    def __init__(self, db, secret, postgres):
        self.db = db
        self.postgres = postgres
        key = hmac.digest(secret, b"TraceLab/model-profiles/v1", hashlib.sha256)
        self.cipher = Fernet(base64.urlsafe_b64encode(key))
        with db() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS llm_profiles (
                id TEXT PRIMARY KEY, settings TEXT NOT NULL, encrypted_token TEXT NOT NULL)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS llm_selection (
                id INTEGER PRIMARY KEY, profile_id TEXT REFERENCES llm_profiles(id))""")
            conn.execute("INSERT INTO llm_selection(id) VALUES(1) ON CONFLICT(id) DO NOTHING")

    def _lock(self, conn):
        if self.postgres:
            conn.execute("SELECT id FROM llm_selection WHERE id=1 FOR UPDATE")
        else:
            conn.execute("BEGIN IMMEDIATE")

    @staticmethod
    def _get(conn, profile_id):
        row = conn.execute("SELECT * FROM llm_profiles WHERE id=?", (profile_id,)).fetchone()
        if not row:
            raise HTTPException(404, "模型配置不存在。")
        return row

    def _decode(self, row):
        settings = json.loads(row["settings"])
        try:
            token = self.cipher.decrypt(row["encrypted_token"].encode()).decode()
        except InvalidToken:
            raise HTTPException(503, "模型令牌无法解密，请检查 APP_SECRET 或重新录入令牌。") from None
        return dict(settings, api_key=token)

    def active(self):
        with self.db() as conn:
            row = conn.execute("""SELECT p.* FROM llm_profiles p JOIN llm_selection s
                                  ON s.profile_id=p.id WHERE s.id=1""").fetchone()
        return self._decode(row) if row else None

    def listing(self):
        with self.db() as conn:
            rows = conn.execute("SELECT id,settings FROM llm_profiles ORDER BY id").fetchall()
            active = conn.execute("SELECT profile_id FROM llm_selection WHERE id=1").fetchone()["profile_id"]
        return {"profiles": [dict(json.loads(r["settings"]), id=r["id"]) for r in rows],
                "active_id": active, "campus": CAMPUS}

    def resolve(self, conn, data):
        name = _text(data, "name", 64)
        model = _text(data, "model", 160)
        if not name or not re.fullmatch(r"[A-Za-z0-9_./:@-]+", model):
            raise HTTPException(422, "请填写配置名称和正确的模型 ID。")
        settings = dict(name=name, model=model, base_url=normalize_url(_text(data, "base_url", 600)),
                        temperature=_number(data, "temperature", 0, 2),
                        repetition_penalty=_number(data, "repetition_penalty", 0.01, 2))
        token = _text(data, "api_key", 16384)
        profile_id = _text(data, "id", 36)
        if profile_id:
            previous = self._get(conn, profile_id)
            if not token:
                if settings["base_url"] != json.loads(previous["settings"])["base_url"]:
                    raise HTTPException(422, "变更 API 地址必须重新填写令牌。")
                token = self._decode(previous)["api_key"]
        if not re.fullmatch(r"[!-~]+", token) or "\\" in token:
            raise HTTPException(422, "请输入原始 Token，不包含 Bearer、空格或转义符。")
        return dict(settings, api_key=token)

    def save(self, data):
        with self.db() as conn:
            self._lock(conn)
            settings = self.resolve(conn, data)
            encrypted = self.cipher.encrypt(settings.pop("api_key").encode()).decode()
            profile_id = _text(data, "id", 36) or str(uuid.uuid4())
            conn.execute("""INSERT INTO llm_profiles(id,settings,encrypted_token) VALUES(?,?,?)
                            ON CONFLICT(id) DO UPDATE SET settings=excluded.settings,
                            encrypted_token=excluded.encrypted_token""",
                         (profile_id, json.dumps(settings, ensure_ascii=False), encrypted))
            if data.get("activate") is True:
                conn.execute("UPDATE llm_selection SET profile_id=? WHERE id=1", (profile_id,))
        return {"id": profile_id}

    def select(self, profile_id):
        with self.db() as conn:
            self._lock(conn)
            if profile_id:
                self._decode(self._get(conn, profile_id))
            conn.execute("UPDATE llm_selection SET profile_id=? WHERE id=1", (profile_id or None,))

    def remove(self, profile_id):
        with self.db() as conn:
            self._lock(conn)
            self._get(conn, profile_id)
            if conn.execute("SELECT 1 FROM llm_selection WHERE profile_id=?", (profile_id,)).fetchone():
                raise HTTPException(409, "请先切换到其他模型或恢复环境配置。")
            conn.execute("DELETE FROM llm_profiles WHERE id=?", (profile_id,))


def install_routes(app, core, profiles):
    def admin(request):
        if not permitted(core.require_role(request, "examiner")):
            raise HTTPException(403, "当前账号没有模型管理权限。")
        if request.url.scheme != "https" and request.client.host not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(403, "请在本机或通过 HTTPS 管理模型。")

    @app.get("/models")
    def page(request: Request):
        core.require_role(request, "examiner")
        return FileResponse(core.ROOT / "static/models.html")

    @app.get("/api/admin/models")
    def listing(request: Request):
        admin(request)
        env = core.env_llm_settings()
        return dict(profiles.listing(), default_model=env["model"] if env["api_key"] else None)

    @app.post("/api/admin/models")
    def save(request: Request, payload: dict):
        admin(request)
        return profiles.save(payload)

    @app.post("/api/admin/models/select")
    def select(request: Request, payload: dict):
        admin(request)
        if "id" not in payload:
            raise HTTPException(422, "请选择模型。")
        profiles.select(_text(payload, "id", 36))
        return {"ok": True}

    @app.delete("/api/admin/models/{profile_id}")
    def remove(profile_id: str, request: Request):
        admin(request)
        profiles.remove(profile_id)
        return {"ok": True}

    @app.post("/api/admin/models/check")
    async def check(request: Request, payload: dict):
        admin(request)
        with profiles.db() as conn:
            config = profiles.resolve(conn, payload)
        checks = []
        for kind in ("chat", "stream", "agent"):
            start = time.monotonic()
            try:
                messages = [{"role": "user", "content": "请只回复 OK"}]
                if kind == "chat":
                    await core.call_qwen(messages, max_tokens=256, config=config)
                else:
                    if kind == "agent":
                        messages[0]["content"] = '只输出一个 JSON 对象 {"action":"finish_task","arguments":{"summary":"OK"}}'
                    chunks = [part async for event, part in core.stream_qwen(
                        messages, max_tokens=256, json_mode=kind == "agent", config=config) if event == "delta"]
                    if kind == "agent":
                        action = core.QwenModelController._parse_action("".join(chunks))
                        if action.get("action") != "finish_task":
                            raise ValueError()
                result = {"ok": True}
            except HTTPException as exc:
                result = {"ok": False, "error": exc.detail}
            except (TypeError, ValueError, AttributeError, KeyError):
                result = {"ok": False, "error": "模型没有按要求返回可解析的内容。"}
            checks.append(dict(result, kind=kind, ms=round((time.monotonic()-start)*1000)))
            if not result["ok"] and any(s in result["error"] for s in ("401", "403", "429")):
                break
        return {"ok": all(c["ok"] for c in checks), "checks": checks}
