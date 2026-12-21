"""Run the same generation and EvalPlus checks without a candidate adapter."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("assets", type=Path)
    parser.add_argument("--multiarith", action="store_true")
    args = parser.parse_args()
    benchmark = "math_test" if args.multiarith else "eval"
    check = "math_check.py" if args.multiarith else "check.py"
    root = args.assets.resolve()
    image = os.getenv("TRAIN_QWEN_IMAGE", "tracelab-qwen:1")
    device = os.getenv("TRAIN_GPU_DEVICE", "0")
    judge = Path(__file__).resolve().parent / "judge"
    options = [
        "docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
        "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=128",
        "--memory=4g", "--cpus=4", "--user=65534:65534", "--tmpfs=/tmp:rw,nosuid,size=512m",
        "-e", "HOME=/tmp", "-v", f"{judge}:/judge:ro", "-v", f"{root/benchmark}:/benchmark:ro",
    ]
    with tempfile.TemporaryDirectory() as output:
        Path(output).chmod(0o777)
        subprocess.run(options + ["--gpus", f"device={device}", "-v", f"{root/'model'}:/base:ro",
                                  "-v", f"{output}:/output", image, "python", "-B", "/judge/generate.py"]
                       + (["--multiarith"] if args.multiarith else []),
                       check=True)
        subprocess.run(options + ["-v", f"{output}:/predictions:ro", image, "python", "-B",
                                  f"/judge/{check}"], check=True)


if __name__ == "__main__":
    main()
