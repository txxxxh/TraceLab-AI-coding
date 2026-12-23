"""Trusted execution policies for the packaged expert projects."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parent / "courseware" / "expert"
# Keys and container capabilities are server-owned, never taken from an exam payload.
PROJECTS = {
    "expert-marc": ("marc", "后端工程师", "openlibrary/catalog/marc/parse.py", "read_edition", 64),
    "expert-cargo": ("cargo", "后端工程师", "mesonbuild/cargo/version.py", "convert", 16),
    "expert-intersphinx": ("intersphinx", "后端工程师", "sphinx/ext/intersphinx/_load.py", "load_mappings", 28),
    "expert-models": ("models", "LLM 工程师", "mlflow/store/tracking/file_store.py", "FileStore", 26),
    "expert-coordinates": ("coordinates", "Research Scientist", "xarray/core/coordinate_transform.py", "CoordinateTransform", 14),
    "expert-wheel": ("wheel", "后端工程师", "setuptools/command/bdist_wheel.py", "bdist_wheel", 30),
    "expert-tracing": ("tracing", "LLM 工程师", "mlflow/tracing/fluent.py", "start_span", 56),
    "expert-liger": ("liger", "LLM 工程师", "src/liger_kernel/transformers/model/qwen2.py", "lce_forward", 11),
}
COMMAND = ["python", "-B", "tests/run.py"]


def profile(task):
    return PROJECTS.get(task.get('id')) if task.get('level') == '专家级' else None


def image(task):
    if task["id"] == "expert-liger":
        return os.environ.get("EXPERT_GPU_IMAGE", "tracelab-expert-gpu:1")
    return os.environ.get("EXPERT_CPU_IMAGE", "tracelab-expert:1")


def sandbox_limits(project, tmpfs):
    if not project:
        return ["--memory=128m", "--memory-swap=128m", "--cpus=0.5", "--pids-limit=64", "--tmpfs="+tmpfs]
    gpu = project[0] == 'liger'
    memory = "4g" if gpu else "3g"
    args = ["--memory="+memory, "--memory-swap="+memory, "--cpus=2", "--pids-limit=256",
            "--tmpfs=/tmp:rw,nosuid," + ("exec" if gpu else "noexec") + ",size=1024m",
            "-e", "HOME=/tmp", "-e", "OPENBLAS_NUM_THREADS=1"]
    if gpu:
        args.extend(["--gpus", "device="+os.getenv("TRAIN_GPU_DEVICE", "0")])
    return args


def archive_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage(task, work, *, hidden=False):
    project = profile(task)
    if not project:
        return
    name = "checks.zip" if hidden else "runtime.zip"
    source = ROOT / project[0] / name
    if archive_hash(source) != json.loads(task['hidden_tests'])[name]:
        raise ValueError("专家题资源与考试版本不匹配")
    shutil.copyfile(source, work / name)


def result(output, returncode, expected):
    match = re.search(r"EXPERT_RESULT (\d+) (\d+) (\d+)\s*$", output)
    if not match or int(match[1]) != returncode:
        return {"status": "runner_error", "passed": None, "total": None, "output": output[-6000:],
                "summary": "专家题评测未完成，请检查镜像、显存和容器日志"}
    passed, total = int(match[2]), int(match[3])
    success = returncode == 0 and passed == total == expected
    if not success and (total != expected or passed >= expected):
        passed = 0
    return {"status": "passed" if success else "failed", "passed": passed, "total": expected,
            "output": output[-6000:], "summary": f"{passed}/{expected} 项通过"}
