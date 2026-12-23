"""Install the optional expert images. No model weights or benchmark downloads."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from dotenv import load_dotenv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", action="store_true", help="also build and probe the Liger/CUDA image")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    load_dotenv(root / ".env", override=False)
    cpu = os.getenv("EXPERT_CPU_IMAGE", "tracelab-expert:1")
    gpu = os.getenv("EXPERT_GPU_IMAGE", "tracelab-expert-gpu:1")

    def docker(*command):
        subprocess.run(["docker", *command], cwd=root, check=True)

    if subprocess.run(["docker", "image", "inspect", "tracelab-python-runner:3.12-v1"],
                      capture_output=True, cwd=root).returncode:
        # Preserve the Python Dockerfile's root-relative COPY without sending
        # the platform database or .env as part of the build context.
        with tempfile.TemporaryDirectory() as context:
            folder = Path(context) / "runners" / "python"
            folder.mkdir(parents=True)
            shutil.copyfile(root / "runners/python/requirements.txt", folder / "requirements.txt")
            docker("build", "-f", "runners/python/Dockerfile", "-t", "tracelab-python-runner:3.12-v1", context)
    docker("build", "-t", cpu, "runners/expert")
    dry_run = ["run", "--rm", "--pull=never", "--network=none", "--read-only",
               "--user=65534:65534", "--tmpfs=/tmp:rw,nosuid,size=256m"]
    docker(*dry_run, cpu, "python", "-B", "-c", "import pytest,numpy,pandas,web,pymarc,lxml,sqlalchemy")
    if not args.gpu:
        return
    if subprocess.run(["docker", "image", "inspect", "tracelab-qwen:1"],
                      capture_output=True, cwd=root).returncode:
        with tempfile.TemporaryDirectory() as wheels:
            subprocess.run([sys.executable, "-m", "pip", "download", "--platform", "manylinux2014_x86_64",
                            "--python-version", "311", "--no-deps", "--only-binary=:all:", "--require-hashes",
                            "-r", "runners/qwen/requirements.txt", "-d", wheels], cwd=root, check=True)
            docker("build", "-t", "tracelab-qwen:1", "-f", "runners/qwen/Dockerfile", wheels)
    docker("build", "-t", gpu, "-f", "runners/expert/Dockerfile.gpu", "runners/expert")
    docker(*dry_run, "--gpus", "device="+os.getenv("TRAIN_GPU_DEVICE", "0"), gpu,
           "python", "-B", "-c", "import torch,triton,transformers,pytest; print(torch.cuda.get_device_name())")


if __name__ == "__main__":
    main()
