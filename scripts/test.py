"""Cross-platform test orchestration for the TraceLab repository."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
DEFAULT_TIMEOUT = 600


@dataclass(frozen=True)
class Step:
    name: str
    command: list[str]


def discover_frontend_tests(root: Path = ROOT) -> list[Path]:
    return sorted((root / "tests" / "frontend").glob("*.test.mjs"))


def report_paths(reports_dir: Path, prefix: str) -> set[Path]:
    return {
        reports_dir / f"junit-{prefix}.xml",
        reports_dir / f"pytest-{prefix}-report.html",
        reports_dir / f"coverage-{prefix}.xml",
        reports_dir / f"coverage-{prefix}",
    }


def build_pytest_command(
    root: Path,
    *,
    test_path: str,
    report_prefix: str,
    include_real_services: bool,
    reports_dir: Path | None = None,
) -> list[str]:
    reports_dir = reports_dir or root / "reports"
    command = [sys.executable, "-m", "pytest", "-q", test_path]
    command.extend([f"--junitxml={reports_dir / f'junit-{report_prefix}.xml'}"])
    command.extend([f"--html={reports_dir / f'pytest-{report_prefix}-report.html'}", "--self-contained-html"])
    command.extend([f"--cov=app", f"--cov=tasks"])
    command.extend([f"--cov-report=term-missing"])
    command.extend([f"--cov-report=xml:{reports_dir / f'coverage-{report_prefix}.xml'}"])
    command.extend([f"--cov-report=html:{reports_dir / f'coverage-{report_prefix}'}"])
    command.extend(["--basetemp", str(root / ".pytest_tmp_runner" / f"{report_prefix}-{os.getpid()}")])
    if not include_real_services:
        command.extend(["-m", "not real_service"])
    return command


def build_frontend_command(root: Path) -> list[str]:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js 22 is required for frontend tests")
    files = discover_frontend_tests(root)
    if not files:
        raise RuntimeError("No frontend test files found")
    return [node, "--test", *(str(path) for path in files)]


def build_quick_pytest_command(root: Path, test_path: str, include_real_services: bool) -> list[str]:
    command = [sys.executable, "-m", "pytest", "-q", test_path]
    command.extend(["--basetemp", str(root / ".pytest_tmp_runner" / f"quick-{os.getpid()}")])
    if not include_real_services:
        command.extend(["-m", "not real_service"])
    return command


def run_steps(steps: Iterable[Step], run_step: Callable[[Step], int]) -> int:
    status = 0
    for step in steps:
        try:
            result = run_step(step)
        except Exception as exc:  # pragma: no cover - defensive process boundary
            print(f"[{step.name}] could not start: {exc}", file=sys.stderr)
            result = 1
        if result:
            status = 1
    return status


def _remove_report_paths(paths: Iterable[Path]) -> None:
    for path in paths:
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()


def _run_process(step: Step, root: Path, timeout: int, output_path: Path | None = None) -> int:
    print(f"\n=== {step.name} ===")
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as output:
            completed = subprocess.run(
                step.command,
                cwd=root,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=False,
            )
    else:
        completed = subprocess.run(step.command, cwd=root, timeout=timeout, check=False)
    return completed.returncode


def _run_process_safe(step: Step, root: Path, timeout: int, output_path: Path | None = None) -> int:
    try:
        return _run_process(step, root, timeout, output_path)
    except subprocess.TimeoutExpired:
        print(f"[{step.name}] timed out after {timeout} seconds", file=sys.stderr)
        return 1


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("all", "backend", "unit", "integration", "frontend", "static", "quick"),
    )
    parser.add_argument("--include-real-services", action="store_true")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    return parser.parse_args(argv)


def _make_steps(args: argparse.Namespace, root: Path, reports_dir: Path) -> list[Step]:
    include_real = args.include_real_services
    unit = Step("unit", build_pytest_command(root, test_path="tests/unit", report_prefix="unit", include_real_services=include_real, reports_dir=reports_dir))
    integration = Step("integration", build_pytest_command(root, test_path="tests/integration", report_prefix="integration", include_real_services=include_real, reports_dir=reports_dir))
    frontend = Step("frontend", build_frontend_command(root))
    static = Step("static", [sys.executable, "-m", "compileall", "-q", "app.py", "tasks", "tests"])
    if args.command == "unit":
        return [unit]
    if args.command == "backend":
        return [unit, integration]
    if args.command == "integration":
        return [integration]
    if args.command == "frontend":
        return [frontend]
    if args.command == "static":
        return [static]
    if args.command == "quick":
        return [
            Step("unit", build_quick_pytest_command(root, "tests/unit", include_real)),
            Step("integration", build_quick_pytest_command(root, "tests/integration", include_real)),
            frontend,
        ]
    return [unit, integration, frontend, static]


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    reports_dir = ROOT / "reports"
    reports_dir.mkdir(exist_ok=True)
    steps = _make_steps(args, ROOT, reports_dir)
    owned = set()
    for step in steps:
        if step.name in {"unit", "integration"}:
            owned.update(report_paths(reports_dir, step.name))
        elif step.name == "frontend":
            owned.add(reports_dir / "frontend-tap.txt")
    _remove_report_paths(owned)

    def execute(step: Step) -> int:
        output = reports_dir / "frontend-tap.txt" if step.name == "frontend" and args.command != "quick" else None
        return _run_process_safe(step, ROOT, args.timeout, output)

    status = run_steps(steps, execute)
    print("\nTest run passed" if status == 0 else "\nTest run failed")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
