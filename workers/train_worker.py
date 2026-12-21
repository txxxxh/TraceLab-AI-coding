"""Standalone CPU/GPU training worker. Run on the Docker host, outside Uvicorn."""

import argparse
import json
import math
import os
import queue
import re
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlparse


MATH_TASK = "qwen-multiarith"
QWEN_TASKS = {"qwen-humaneval-plus", MATH_TASK}


def safe_snapshot_path(raw):
    path = PurePosixPath(raw)
    if (not raw or "\\" in raw or path.is_absolute() or raw != path.as_posix()
            or any(part in {"", ".", ".."} or part.startswith(".") for part in path.parts)):
        raise ValueError("unsafe training snapshot path")
    return path


def docker_command(job, workspace, output, image, gpu_device, worker_id=None):
    config = job["config"]
    module = config["module"]
    if not re.fullmatch(r"app(?:\.[A-Za-z_][A-Za-z0-9_]*)+", module):
        raise ValueError("invalid training module")
    command = sandbox_command(job, workspace, output, gpu_device, worker_id)
    if job.get("task_id") in QWEN_TASKS:
        assets = Path(os.environ["TRAIN_QWEN_ROOT"]).resolve()
        command += readonly_mount(assets / "model", "/base")
        split = "math_train" if job["task_id"] == MATH_TASK else "train"
        command += readonly_mount(assets / split, "/data")
    return command + [image, "python", "-B", "-m", module]


def sandbox_command(job, workspace, output, gpu_device, worker_id):
    backend = job["backend"]
    memory = os.getenv("TRAIN_GPU_MEMORY", "16g") if backend == "gpu" else os.getenv("TRAIN_CPU_MEMORY", "4g")
    cpus = os.getenv("TRAIN_GPU_CPUS", "4") if backend == "gpu" else os.getenv("TRAIN_CPU_CPUS", "2")
    max_file_bytes = max(1, int(os.getenv("TRAIN_MAX_ARTIFACT_MB", "100"))) * 1024 * 1024
    name = "tracelab-train-" + job["id"]
    command = ["docker", "run", "--rm", "--pull=never", "--name", name,
               "--network=none", "--read-only", "--cap-drop=ALL",
               "--security-opt=no-new-privileges", "--pids-limit=128",
               "--memory", memory, "--memory-swap", memory, "--cpus", cpus,
               "--ulimit", f"fsize={max_file_bytes}:{max_file_bytes}",
               "--user=65534:65534", "--tmpfs=/tmp:rw,nosuid,size=512m",
               "--mount", f"type=bind,src={workspace},dst=/workspace,readonly",
               "--workdir", "/workspace", "-e", "PYTHONDONTWRITEBYTECODE=1",
               "-e", "HOME=/tmp", "-e", "XDG_CACHE_HOME=/tmp/.cache",
               "-e", "TRAIN_OUTPUT_DIR=/output", "-e", f"TRAIN_BACKEND={backend}"]
    if output is not None:
        command += ["--mount", f"type=bind,src={output},dst=/output"]
    if worker_id:
        command += ["--label", f"tracelab.worker={worker_id}"]
    if backend == "gpu":
        command += ["--gpus", f"device={gpu_device}"]
    return command


def collect_output(pipe, chunks):
    while True:
        chunk = os.read(pipe.fileno(), 4096)
        if not chunk:
            return
        try:
            chunks.put_nowait(chunk.decode("utf-8", errors="replace"))
        except queue.Full:
            try:
                chunks.get_nowait()
            except queue.Empty:
                pass
            chunks.put_nowait("[早期日志过多，已截断]\n" + chunk.decode("utf-8", errors="replace"))


def cleanup_orphans(worker_id):
    result = subprocess.run(["docker", "ps", "-q", "--filter", f"label=tracelab.worker={worker_id}"],
                            capture_output=True, text=True, timeout=15)
    if result.returncode:
        raise RuntimeError("cannot list worker containers")
    for container_id in result.stdout.splitlines():
        subprocess.run(["docker", "rm", "-f", container_id], capture_output=True, timeout=15, check=True)


def preflight_image(backend, image, gpu_device):
    command = ["docker", "run", "--rm", "--pull=never", "--network=none"]
    if backend == "gpu":
        command += ["--gpus", f"device={gpu_device}"]
    command += [image, "python", "-c", "import sys; print(sys.version_info[:2])"]
    result = subprocess.run(command, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError("training image or GPU runtime unavailable: "
                           + result.stderr[-500:].decode(errors="replace"))


def upload_results(client, base, headers, worker_id, job, output):
    metrics = {}
    metric_file = output / "metrics.json"
    if not metric_file.is_symlink() and metric_file.is_file() and metric_file.stat().st_size <= 64_000:
        value = json.loads(metric_file.read_text(encoding="utf-8"))
        if isinstance(value, dict):
            metrics = {str(key): val for key, val in list(value.items())[:32]
                       if (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", str(key))
                           and isinstance(val, (str, int, float)) and not isinstance(val, bool)
                           and (not isinstance(val, float) or math.isfinite(val))
                           and (not isinstance(val, str) or len(val) <= 200))}
    uploaded = []
    for path in sorted(output.iterdir()):
        if (path.is_symlink() or not path.is_file()
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", path.name)):
            continue
        if len(uploaded) >= 8:
            break
        with path.open("rb") as stream:
            response = client.post(f"{base}/api/training/worker/jobs/{job['id']}/artifacts/{quote(path.name)}",
                                   headers={**headers, "X-Worker-ID": worker_id}, content=stream, timeout=120)
        response.raise_for_status()
        uploaded.append(path.name)
        control = client.post(f"{base}/api/training/worker/jobs/{job['id']}/progress", headers=headers,
                              json={"worker_id": worker_id, "logs": ""}, timeout=10)
        control.raise_for_status()
        if control.json().get("cancel"):
            raise RuntimeError("training cancelled during artifact upload")
    return metrics


def evaluate_job(job, root, output, image):
    if not job.get("evaluator"):
        return {}
    evaluator, score = root / "evaluator", root / "score"
    evaluator.mkdir()
    score.mkdir()
    evaluator.chmod(0o755)
    score.chmod(0o777)
    (evaluator / "evaluate.py").write_text(job["evaluator"], encoding="utf-8")
    command = ["docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
               "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=64",
               "--memory=2g", "--memory-swap=2g", "--cpus=1", "--user=65534:65534",
               "--tmpfs=/tmp:rw,nosuid,size=128m",
               "--mount", f"type=bind,src={output},dst=/model,readonly",
               "--mount", f"type=bind,src={evaluator},dst=/eval,readonly",
               "--mount", f"type=bind,src={score},dst=/score",
               "-e", "HOME=/tmp", "-e", "XDG_CACHE_HOME=/tmp/.cache",
               "-e", "TRAIN_MODEL_DIR=/model", "-e", "TRAIN_SCORE_DIR=/score",
               image, "python", "-B", "/eval/evaluate.py"]
    result = subprocess.run(command, capture_output=True, timeout=35)
    if result.returncode:
        raise RuntimeError("hidden evaluator failed: " + result.stderr[-500:].decode(errors="replace"))
    path = score / "verified_metrics.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64_000:
        raise RuntimeError("hidden evaluator produced no valid metrics")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or len(value) > 32 or any(
            not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", str(key))
            or isinstance(metric, bool) or not isinstance(metric, (int, float))
            or not math.isfinite(metric) for key, metric in value.items()):
        raise RuntimeError("hidden evaluator metrics are invalid")
    return value


def readonly_mount(folder, target):
    return ["--mount", f"type=bind,src={folder},dst={target},readonly"]


def qwen_command(stage, job, root, assets, image, gpu_device, worker_id):
    judge = Path(__file__).resolve().parents[1] / "runners" / "qwen" / "judge"
    generate = stage == "generate"
    if not generate:
        judge = root / "evaluator"
        judge.mkdir()
        judge.chmod(0o755)
        (judge / "check.py").write_text(job["evaluator"], encoding="utf-8")
    stage_job = dict(job, backend="gpu" if generate else "cpu")
    output = root / "predictions" if generate else None
    command = sandbox_command(stage_job, judge, output, gpu_device, worker_id)
    math_task = job.get("task_id") == MATH_TASK
    command += readonly_mount(assets / ("math_test" if math_task else "eval"), "/benchmark")
    if generate:
        command += readonly_mount(assets / "model", "/base")
        command += readonly_mount(root / "output", "/adapter")
    else:
        # Generated programs never see the adapter, GPU, or a writable results mount.
        command += readonly_mount(root / "predictions", "/predictions")
    command += [image, "python", "-B", f"/workspace/{stage}.py"]
    if generate and math_task:
        command.append("--multiarith")
    return command


def parse_qwen_score(tail, task_id="qwen-humaneval-plus"):
    line = tail.strip().splitlines()[-1]
    if not line.startswith("RESULT "):
        raise ValueError("Missing EvalPlus results")
    score = json.loads(line[7:])
    if task_id == MATH_TASK:
        if (score["total"] != 180 or not 0 <= score["correct"] <= score["valid"] <= 180
                or score["accuracy"] != score["correct"] / 180):
            raise ValueError("Incomplete MultiArith results")
        score["benchmark_score"] = 100 * score["accuracy"]
        score["delta_pp"] = 100 * (score["correct"] - 2) / 180
        return score
    if (score["total"] != 164 or not 0 <= score["plus_passed"] <= 164
            or score["plus_pass1"] != score["plus_passed"] / 164
            or not score["plus_pass1"] <= score["humaneval_pass1"] <= 1):
        raise ValueError("Incomplete EvalPlus results")
    score["benchmark_score"] = 100 * score["plus_pass1"]
    score["delta_pp"] = 100 * (score["plus_passed"] - 73) / 164
    return score


def run_container(command, output, client, base, headers, worker_id, job, started):
    container_name = "tracelab-train-" + job["id"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    chunks = queue.Queue(maxsize=256)
    reader = threading.Thread(target=collect_output, args=(process.stdout, chunks), daemon=True)
    reader.start()
    tail = ""
    max_output_bytes = max(1, int(os.getenv("TRAIN_MAX_OUTPUT_MB", "500"))) * 1024 * 1024
    state = None
    last_log = ""
    while process.poll() is None:
        log = last_log
        while not chunks.empty() and len(log) < 8192:
            log += chunks.get_nowait()
        last_log, log = log[8192:], log[:8192]
        tail = (tail + log)[-8192:]
        try:
            response = client.post(f"{base}/api/training/worker/jobs/{job['id']}/progress",
                                   headers=headers, json={"worker_id": worker_id, "logs": log}, timeout=10)
            response.raise_for_status()
            cancel = response.json()["cancel"]
        except Exception:
            cancel = True  # stop untracked compute if the control plane is unavailable
            state = "failed"
        if cancel:
            state = state or "cancelled"
        if time.monotonic() - started >= job["config"]["max_seconds"]:
            state = "timeout"
        if sum(path.stat().st_size for path in output.rglob("*")
               if path.is_file() and not path.is_symlink()) > max_output_bytes:
            state = "failed"
        if state:
            subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, timeout=15)
            break
        time.sleep(2)
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        state = "timeout"
    reader.join(timeout=2)
    remaining = last_log
    while not chunks.empty():
        remaining += chunks.get_nowait()
    if remaining:
        for index in range(0, len(remaining), 8192):
            try:
                client.post(f"{base}/api/training/worker/jobs/{job['id']}/progress",
                            headers=headers, json={"worker_id": worker_id,
                                                   "logs": remaining[index:index + 8192]}, timeout=10).raise_for_status()
            except Exception:
                break
    state = state or ("completed" if process.returncode == 0 else "failed")
    return state, process.returncode, (tail + remaining)[-8192:]


def run_job(client, base, headers, worker_id, job, image, gpu_device):
    with tempfile.TemporaryDirectory(prefix="tracelab-training-") as folder:
        root = Path(folder)
        workspace, output = root / "workspace", root / "output"
        workspace.mkdir()
        output.mkdir()
        workspace.chmod(0o755)
        output.chmod(0o777)  # container runs as an unprivileged uid
        for raw, content in job["snapshot"].items():
            path = safe_snapshot_path(raw)
            if not isinstance(content, str):
                raise ValueError("invalid snapshot content")
            target = workspace.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        qwen = job.get("task_id") in QWEN_TASKS
        if qwen:
            if job["backend"] != "gpu" or not os.getenv("TRAIN_QWEN_ROOT"):
                return "failed", {}, {}, "Qwen GPU assets not configured"
            assets = Path(os.environ["TRAIN_QWEN_ROOT"]).resolve()
            image = os.getenv("TRAIN_QWEN_IMAGE", "tracelab-qwen:1")
        command = docker_command(job, workspace, output, image, gpu_device, worker_id)
        started = time.monotonic()

        def run(command, folder):
            return run_container(command, folder, client, base, headers, worker_id, job, started)

        state, exit_code, _ = run(command, output)
        metrics, evaluation = {}, {}
        error = "" if state == "completed" else f"训练容器退出码 {exit_code}"
        if state == "completed":
            try:
                if qwen:
                    for name in ("adapter_config.json", "adapter_model.safetensors"):
                        path = output / name
                        if path.is_symlink() or not path.is_file() or path.stat().st_size > 32_000_000:
                            raise ValueError("Invalid LoRA adapter file")
                metrics = upload_results(client, base, headers, worker_id, job, output)
                if qwen:
                    predictions = root / "predictions"
                    predictions.mkdir(mode=0o777)
                    predictions.chmod(0o777)
                    for stage in ("generate", "check"):
                        command = qwen_command(stage, job, root, assets, image, gpu_device, worker_id)
                        state, code, tail = run(command, predictions)
                        if state != "completed":
                            return state, metrics, {}, f"{stage} failed ({code})"
                    evaluation = parse_qwen_score(tail, job["task_id"])
                else:
                    evaluation = evaluate_job(job, root, output, image)
            except Exception as exc:
                state, error = "failed", f"训练产物或隐藏评估失败：{type(exc).__name__}"
        return state, metrics, evaluation, error


def main():
    import httpx
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    parser = argparse.ArgumentParser(description="TraceLab training worker")
    parser.add_argument("--backend", choices=["cpu", "gpu"], required=True)
    parser.add_argument("--id", default=None)
    args = parser.parse_args()
    base = os.getenv("TRAIN_API_URL", "http://127.0.0.1:8000").rstrip("/")
    parsed = urlparse(base)
    if not (parsed.scheme == "https" or
            (parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"})):
        parser.error("remote TRAIN_API_URL must use HTTPS")
    token = os.getenv("TRAIN_WORKER_TOKEN", "").strip()
    if len(token) < 32:
        parser.error("set TRAIN_WORKER_TOKEN to at least 32 characters")
    image = os.getenv("TRAIN_GPU_IMAGE" if args.backend == "gpu" else "TRAIN_CPU_IMAGE",
                      "" if args.backend == "gpu" else "tracelab-python-runner:3.12-v1").strip()
    if not image:
        parser.error("set TRAIN_GPU_IMAGE to a locally available CUDA/PyTorch image")
    worker_id = args.id or re.sub(r"[^A-Za-z0-9_-]", "-", f"{socket.gethostname()}-{args.backend}")[:64]
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,64}", worker_id):
        parser.error("worker id must contain 3-64 letters, numbers, _ or -")
    headers = {"Authorization": "Bearer " + token}
    gpu_device = os.getenv("TRAIN_GPU_DEVICE", "0")
    cleanup_orphans(worker_id)
    preflight_image(args.backend, image, gpu_device)
    with httpx.Client(limits=httpx.Limits(keepalive_expiry=3)) as client:
        while True:
            try:
                identity = {"worker_id": worker_id, "backend": args.backend}
                client.post(base + "/api/training/worker/heartbeat", headers=headers,
                            json=identity, timeout=10).raise_for_status()
                response = client.post(base + "/api/training/worker/claim", headers=headers,
                                       json=identity, timeout=10)
                response.raise_for_status()
                job = response.json()["job"]
                if not job:
                    time.sleep(5)
                    continue
                try:
                    state, metrics, evaluation, error = run_job(client, base, headers, worker_id, job, image, gpu_device)
                except Exception as exc:
                    state, metrics, evaluation, error = "failed", {}, {}, f"Worker 错误：{type(exc).__name__}"
                for attempt in range(3):
                    try:
                        client.post(f"{base}/api/training/worker/jobs/{job['id']}/finish",
                                    headers=headers, json={"worker_id": worker_id, "state": state,
                                                           "metrics": metrics, "evaluation": evaluation,
                                                           "error": error}, timeout=10).raise_for_status()
                        break
                    except httpx.RequestError:
                        if attempt == 2:
                            raise
                        time.sleep(3)
            except KeyboardInterrupt:
                return
            except Exception as exc:
                print(f"training worker retrying: {type(exc).__name__}: {exc}", flush=True)
                time.sleep(5)


if __name__ == "__main__":
    main()
