from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


RUNNER_PATH = Path(__file__).resolve().parents[2] / "scripts" / "test.py"
SPEC = importlib.util.spec_from_file_location("tracelab_test_runner", RUNNER_PATH)
assert SPEC and SPEC.loader
runner = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = runner
SPEC.loader.exec_module(runner)


def test_discovers_sorted_frontend_test_files(tmp_path):
    frontend = tmp_path / "tests" / "frontend"
    frontend.mkdir(parents=True)
    (frontend / "z.test.mjs").write_text("", encoding="utf-8")
    (frontend / "a.test.mjs").write_text("", encoding="utf-8")
    (frontend / "README.md").write_text("", encoding="utf-8")

    assert runner.discover_frontend_tests(tmp_path) == [
        frontend / "a.test.mjs",
        frontend / "z.test.mjs",
    ]


def test_builds_pytest_command_without_shell_globs(tmp_path):
    command = runner.build_pytest_command(
        tmp_path,
        test_path="tests/unit",
        report_prefix="unit",
        include_real_services=False,
    )

    assert command[:3] == [runner.sys.executable, "-m", "pytest"]
    assert "tests/unit" in command
    assert "-m" in command
    assert "not real_service" in command
    assert "*" not in " ".join(command)


def test_aggregate_steps_continues_after_failure():
    calls = []

    def run_step(step):
        calls.append(step.name)
        return 1 if step.name == "unit" else 0

    steps = [runner.Step("unit", []), runner.Step("integration", [])]

    assert runner.run_steps(steps, run_step) == 1
    assert calls == ["unit", "integration"]


def test_report_paths_are_owned_by_each_step(tmp_path):
    reports = runner.report_paths(tmp_path / "reports", "unit")

    assert reports == {
        tmp_path / "reports" / "junit-unit.xml",
        tmp_path / "reports" / "pytest-unit-report.html",
        tmp_path / "reports" / "coverage-unit.xml",
        tmp_path / "reports" / "coverage-unit",
    }


def test_builds_performance_and_coverage_commands(tmp_path):
    perf_cmd = runner.build_pytest_command(
        tmp_path,
        test_path="tests/performance",
        report_prefix="performance",
        include_real_services=False,
        with_coverage=False,
    )
    assert "tests/performance" in perf_cmd
    assert "--cov=app" not in perf_cmd

    cov_cmd = runner.build_pytest_command(
        tmp_path,
        test_path="tests",
        report_prefix="combined",
        include_real_services=False,
        with_coverage=True,
        fail_under=80,
    )
    assert "--cov-fail-under=80" in cov_cmd
