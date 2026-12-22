"""Admin-controlled, outbound SSH sessions for explicitly selected training nodes."""
import base64
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import threading

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, SecretStr, ValidationError

ROOT = Path(__file__).resolve().parent
# No submitted strings are interpolated into the shell command. Each connection
# receives a private temporary installation, removed on EOF.
BOOTSTRAP = """
import json, pathlib, runpy, sys, tempfile
with tempfile.TemporaryDirectory(prefix="tracelab-ssh-") as folder:
    root = pathlib.Path(folder)
    for name, source in json.loads(sys.stdin.buffer.readline()).items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf8")
    sys.path.insert(0, str(root / "workers"))
    runpy.run_path(str(root / "workers/ssh_agent.py"), run_name="__main__")
"""
COMMAND = "python3 -I -u -c " + shlex.quote(BOOTSTRAP)
IMAGE = r"^[a-zA-Z0-9][a-zA-Z0-9._/:@-]{0,199}$"


def is_node_id(worker_id):
    return re.fullmatch(r"ssh-[0-9a-f]{20}", worker_id) is not None


class Connection(BaseModel):
    alias: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    host: str = Field(pattern=r"^[a-zA-Z0-9:][a-zA-Z0-9.:-]{0,252}$")
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}$")
    fingerprint: str = Field(pattern=r"^SHA256:[A-Za-z0-9+/]{43}$")
    password: SecretStr = SecretStr("")
    private_key: SecretStr = SecretStr("")
    backend: str = Field(pattern="^(cpu|gpu)$")
    device: int = Field(default=0, ge=0, le=255)
    image: str = Field(pattern=IMAGE)
    qwen_root: str = Field(default="", pattern=r"^(/[^,\r\n\x00]{1,250})?$")
    qwen_image: str = Field(default="tracelab-qwen:1", pattern=IMAGE)


def permitted(user):
    allowed = os.getenv("TRAIN_SSH_ADMIN_IDS", "").split(",")
    return user["role"] == "examiner" and user["id"] in {x.strip() for x in allowed if x.strip()}


def fingerprint(key):
    digest = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


class ConnectionErrorSafe(Exception):
    """Only controlled, non-secret messages can be returned to the browser."""


def connect(config):
    import paramiko

    class PinnedHost(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            if not hmac.compare_digest(fingerprint(key), config.fingerprint):
                raise ConnectionErrorSafe("主机指纹不匹配，已在认证前断开")

    password = config.password.get_secret_value() or None
    key = None
    if config.private_key.get_secret_value():
        for kind in (paramiko.Ed25519Key, paramiko.RSAKey, paramiko.ECDSAKey):
            try:
                key = kind.from_private_key(io.StringIO(config.private_key.get_secret_value()), password=password)
                break
            except (paramiko.SSHException, ValueError, TypeError):
                continue
        if key is None:
            raise ConnectionErrorSafe("私钥格式或解密口令不正确")
        password = None
    elif not password:
        raise ConnectionErrorSafe("请输入密码或私钥")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(PinnedHost())
    try:
        client.connect(config.host, port=config.port, username=config.username,
                       pkey=key, password=password, allow_agent=False, look_for_keys=False,
                       timeout=10, banner_timeout=10, auth_timeout=15, channel_timeout=15)
        client.get_transport().set_keepalive(15)
        return client
    except Exception:
        client.close()
        raise


def read_event(stream):
    line = stream.readline(256 * 1024)
    if not line.endswith(b"\n"):
        raise EOFError("SSH agent closed the session")
    return json.loads(line)


def send(channel, msg):
    channel.sendall(json.dumps(msg, ensure_ascii=False).encode() + b"\n")


def chunks(reader, remaining):
    while remaining:
        chunk = reader.read(min(65536, remaining))
        if not chunk:
            raise EOFError("incomplete artifact")
        remaining -= len(chunk)
        yield chunk


class Node:
    def __init__(self, config):
        self.id = "ssh-" + secrets.token_hex(10)
        self.alias = config.alias
        self.backend = config.backend
        self.qwen = bool(config.qwen_root)
        self.host = config.host
        self.port = config.port
        self.device = config.device
        self.devices = ""
        self.status = "connecting"
        self.stop = threading.Event()
        self.client = None

    def public(self):
        return dict(id=self.id, alias=self.alias, backend=self.backend, qwen=self.qwen)

    def detail(self):
        return dict(self.public(), host=self.host, port=self.port, device=self.device,
                    devices=self.devices, status=self.status)

    def open(self, config):
        self.client = connect(config)
        self.channel = self.client.get_transport().open_session(timeout=10)
        self.channel.settimeout(145)
        self.channel.exec_command(COMMAND)
        self.reader = self.channel.makefile("rb")
        files = ("workers/train_worker.py", "workers/ssh_agent.py", "runners/qwen/judge/generate.py")
        send(self.channel, {name: (ROOT / name).read_text(encoding="utf8") for name in files})
        send(self.channel, dict(worker_id=self.id, backend=self.backend, device=self.device,
                                image=config.image, qwen_root=config.qwen_root, qwen_image=config.qwen_image))
        event = self.read()
        if event.get("error") == "Qwen 资源不完整，请检查资源目录":
            raise ConnectionErrorSafe("Qwen 资源不完整，请检查资源目录")
        if event["op"] != "ready":
            raise ConnectionErrorSafe("远端预检失败，请检查 Python、Docker、显卡、镜像及 Qwen 资源目录")
        self.channel.settimeout(130)
        self.status = "idle"

    def read(self):
        event = read_event(self.reader)
        if isinstance(event.get("devices"), str):
            self.devices = event["devices"][:2048]
        return event

    def close(self):
        self.stop.set()
        if self.client:
            self.client.close()

    def execute(self, api, job):
        # The remote never supplies URLs, credentials, worker IDs or job IDs.
        path = "/api/training/worker/jobs/" + job["id"]
        send(self.channel, job)
        while True:
            msg = self.read()
            if msg["op"] == "progress":
                progress = dict(worker_id=self.id, logs=msg["logs"])
                reply = api.post(path + "/progress", json=progress).raise_for_status().json()
                send(self.channel, dict(ok=True, cancel=reply["cancel"]))
            elif msg["op"] == "artifact":
                name, size = msg["name"], msg["size"]
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", name):
                    raise ValueError("invalid artifact name")
                limit = max(1, int(os.getenv("TRAIN_MAX_ARTIFACT_MB", "100"))) * 1024**2
                if type(size) is not int or not 0 <= size <= limit:
                    raise ValueError("invalid artifact size")
                api.post(path + "/artifacts/" + name, headers={"X-Worker-ID": self.id},
                         content=chunks(self.reader, size), timeout=120).raise_for_status()
                send(self.channel, {"ok": True})
            elif msg["op"] == "finish":
                result = {k: msg[k] for k in ("state", "metrics", "evaluation", "error")}
                api.post(path + "/finish", json=dict(result, worker_id=self.id)).raise_for_status()
                return
            else:
                raise ValueError("unexpected SSH message")

    def serve(self, port, core):
        # Use the ASGI listener port, never the browser Host header or an SSH-provided URL.
        identity = dict(worker_id=self.id, backend=self.backend)
        token = os.environ["TRAIN_WORKER_TOKEN"].strip()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=15,
                              headers={"Authorization": "Bearer " + token}) as api:
                while not self.stop.is_set():
                    api.post("/api/training/worker/heartbeat", json=identity).raise_for_status()
                    result = api.post("/api/training/worker/claim", json=identity).raise_for_status()
                    job = result.json()["job"]
                    if job:
                        self.status = "busy"
                        self.execute(api, job)
                        self.status = "idle"
                    else:
                        send(self.channel, None)
                        if self.read()["op"] != "idle":
                            raise ValueError("unexpected response")
                        self.stop.wait(4)
        except Exception:
            self.status = "offline"
        finally:
            self.close()
            with core.db() as db:
                db.execute("DELETE FROM training_workers WHERE id=?", (self.id,))
                db.execute("""UPDATE training_jobs SET state='failed',finished_at=?,error=?
                              WHERE worker_id=? AND state IN ('queued','running')""",
                           (core.now(), "SSH 连接中断", self.id))


def install_ssh_routes(app, core):
    nodes = {}
    lock = threading.Lock()

    def admin(request):
        user = core.require_role(request, "examiner")
        if not permitted(user):
            raise HTTPException(403, "当前账号没有 SSH 算力管理权限")
        if request.url.scheme != "https" and request.client.host not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(403, "远程访问 SSH 管理请使用 HTTPS")

    def available(task, online):
        with lock:
            return [n.public() for n in nodes.values()
                    if n.id in online and n.status in ("idle", "busy")
                    and n.backend in task["training"]["backends"]
                    and (not task["id"].startswith("qwen-") or n.qwen)]

    @app.get("/ssh")
    def page(request: Request):
        admin(request)
        return FileResponse(ROOT / "static/ssh.html")

    @app.get("/api/admin/ssh")
    def listing(request: Request):
        admin(request)
        with lock:
            return [n.detail() for n in nodes.values()]

    @app.post("/api/admin/ssh")
    def add(payload: dict, request: Request):
        admin(request)
        if len(os.getenv("TRAIN_WORKER_TOKEN", "").strip()) < 32:
            raise HTTPException(503, "请先配置 TRAIN_WORKER_TOKEN")
        try:
            config = Connection.model_validate(payload)
        except ValidationError:
            raise HTTPException(422, "请核对主机、用户名、端口、SHA256 指纹及镜像格式") from None
        if len(config.private_key.get_secret_value()) > 65536 or len(config.password.get_secret_value()) > 4096:
            raise HTTPException(422, "认证信息过长")
        if config.qwen_root and config.backend != "gpu":
            raise HTTPException(422, "Qwen 需要 GPU")
        node = Node(config)
        with lock:
            if any(n.alias == node.alias for n in nodes.values()):
                raise HTTPException(409, "此节点名称已使用")
            nodes[node.id] = node
        try:
            node.open(config)
            port = request.scope["server"][1]
            threading.Thread(target=node.serve, args=(port, core), daemon=True).start()
        except Exception as exc:
            node.close()
            with lock:
                nodes.pop(node.id, None)
            message = str(exc) if isinstance(exc, ConnectionErrorSafe) else "连接失败，请检查 SSH 地址、认证信息和 Python 3 环境"
            raise HTTPException(502, message) from None
        return node.detail()

    @app.delete("/api/admin/ssh/{node_id}")
    def disconnect(node_id: str, request: Request):
        admin(request)
        with lock:
            node = nodes.get(node_id)
            if not node:
                raise HTTPException(404, "节点不存在")
            with core.db() as db:
                active = db.execute("""SELECT 1 FROM training_jobs WHERE worker_id=?
                    AND state IN ('queued','running')""", (node.id,)).fetchone()
            if active or node.status == "connecting":
                raise HTTPException(409, "连接或训练中，请稍后再断开")
            nodes.pop(node_id)
        node.close()
        return {"ok": True}

    @app.on_event("shutdown")
    def shutdown():
        with lock:
            active = list(nodes.values())
            nodes.clear()
        for node in active:
            node.close()

    return available
