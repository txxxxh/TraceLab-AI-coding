"""Stdio side of a single SSH connection. Requires only Python and Docker."""
import json
import os
import shutil
import subprocess
import sys
import time

import train_worker as worker


def receive():
    line = sys.stdin.buffer.readline(16 * 1024 * 1024)
    if not line.endswith(b"\n"):
        raise EOFError()
    return json.loads(line)


def send(message):
    sys.stdout.buffer.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")
    sys.stdout.buffer.flush()


def devices():
    try:
        result = subprocess.run(
            [shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi", "--query-gpu=index,name,memory.used,memory.total,utilization.gpu",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
        return result.stdout.strip()[:2048] if not result.returncode else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


class Reply:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        if not self.body.get("ok"):
            raise RuntimeError("SSH bridge rejected request")

    def json(self):
        return self.body


class Bridge:
    last_sample = 0

    def post(self, url, *, content=None, json=None, **kwargs):
        if content is not None:
            send(dict(op="artifact", name=url.rsplit("/", 1)[-1],
                      size=os.fstat(content.fileno()).st_size))
            shutil.copyfileobj(content, sys.stdout.buffer, 65536)
            sys.stdout.buffer.flush()
        else:
            message = dict(op="progress", logs=json["logs"])
            if time.monotonic() - self.last_sample >= 15:
                message["devices"] = devices()
                self.last_sample = time.monotonic()
            send(message)
        return Reply(receive())


def run():
    cfg = receive()
    mode = cfg["backend"]
    device = str(cfg["device"])
    image = cfg["image"]
    worker_id = cfg["worker_id"]
    if cfg["qwen_root"]:
        os.environ["TRAIN_QWEN_ROOT"] = cfg["qwen_root"]
        os.environ["TRAIN_QWEN_IMAGE"] = cfg["qwen_image"]
    try:
        worker.preflight_image(mode, image, device)
        if cfg["qwen_root"]:
            for path in ("model/model.safetensors", "train/mbpp_train.jsonl",
                         "eval/HumanEvalPlus.jsonl.gz", "math_train/multiarith.json",
                         "math_test/multiarith.json"):
                if not os.path.isfile(os.path.join(cfg["qwen_root"], path)):
                    send(dict(op="error", error="Qwen 资源不完整，请检查资源目录"))
                    return
            worker.preflight_image(mode, cfg["qwen_image"], device)
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        send(dict(op="error", error="Docker 预检失败，请检查权限、本地镜像和 GPU 设备"))
        return
    send(dict(op="ready", devices=devices()))
    client = Bridge()
    while True:
        job = receive()
        if job is None:
            send(dict(op="idle", devices=devices()))
            continue
        try:
            state, metrics, evaluation, error = worker.run_job(
                client, "", {}, worker_id, job, image, device)
        except Exception as exc:
            state, metrics, evaluation, error = "failed", {}, {}, type(exc).__name__
        send(dict(op="finish", state=state, metrics=metrics, evaluation=evaluation, error=error))


if __name__ == "__main__":
    try:
        run()
    except (EOFError, BrokenPipeError):
        pass
