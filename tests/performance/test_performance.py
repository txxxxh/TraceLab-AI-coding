"""Performance, latency SLA, and concurrency tests for TraceLab.

Marked with ``@pytest.mark.performance`` so they can be executed standalone via
``python scripts/test.py performance`` or as part of ``python scripts/test.py all``.
Thresholds are intentionally sized to remain stable across Windows/Linux CI
runners while catching severe regressions or SQLite lock contention.
"""

from __future__ import annotations

import statistics
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from fastapi.testclient import TestClient


pytestmark = pytest.mark.performance


def _percentile(samples_ms: list[float], pct: float) -> float:
    ordered = sorted(samples_ms)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def test_api_read_endpoints_latency_sla(candidate_client, examiner_client):
    """Core read endpoints should maintain low p95 latency under repeated requests."""
    client = candidate_client["client"]
    examiner = examiner_client["client"]

    endpoints = [
        ("GET /api/health", lambda: client.get("/api/health")),
        ("GET /api/tasks", lambda: client.get("/api/tasks")),
        ("GET /api/tasks/recommend", lambda: examiner.get("/api/tasks/recommend", params={"role": "后端工程师"})),
    ]

    for label, call in endpoints:
        # Warm-up call
        assert call().status_code == 200
        timings_ms: list[float] = []
        for _ in range(30):
            start = time.perf_counter()
            resp = call()
            timings_ms.append((time.perf_counter() - start) * 1000.0)
            assert resp.status_code == 200
        p50 = statistics.median(timings_ms)
        p95 = _percentile(timings_ms, 95)
        assert p95 < 250.0, f"{label} p95={p95:.1f}ms (p50={p50:.1f}ms) exceeded 250ms SLA"


def test_session_lifecycle_latency_sla(candidate_client):
    """End-to-end session create -> edit -> notes -> submit should complete promptly."""
    client = candidate_client["client"]
    start = time.perf_counter()

    created = client.post("/api/sessions")
    assert created.status_code == 200
    session = created.json()
    sid = session["id"]
    path = session["task"]["editable"][0]

    saved = client.put(
        f"/api/sessions/{sid}/file",
        json={"path": path, "content": session["files"][path] + "\n# perf check\n", "revision": 0},
    )
    assert saved.status_code == 200

    noted = client.put(f"/api/sessions/{sid}/notes", json={"text": "性能基准测试记录：边界条件已检查。"})
    assert noted.status_code == 200

    submitted = client.post(f"/api/sessions/{sid}/submit")
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"

    elapsed_ms = (time.perf_counter() - start) * 1000.0
    assert elapsed_ms < 5000.0, f"Full session lifecycle took {elapsed_ms:.1f}ms (> 5000ms SLA)"


def test_concurrent_candidate_exam_joins_and_saves(isolated_app, examiner_client):
    """Multiple candidates joining the same exam and saving code concurrently must succeed cleanly."""
    examiner = examiner_client["client"]
    exam = examiner.post("/api/exams", json={
        "task_id": "backend-config-parse",
        "duration_minutes": 45,
        "max_attempts": 1,
    }).json()
    code = exam["exam_code"]

    workers = 6

    def run_candidate(index: int) -> tuple[str, float]:
        t0 = time.perf_counter()
        with closing(TestClient(isolated_app.app)) as client:
            suffix = f"{index}_{uuid.uuid4().hex[:8]}"
            reg = client.post("/api/auth/register", json={
                "username": f"perf_cand_{suffix}",
                "display_name": f"Perf Candidate {index}",
                "password": "secret88",
                "role": "candidate",
            })
            assert reg.status_code == 200, reg.text
            client.headers.update({"X-CSRF-Token": client.cookies.get("tracelab_csrf", "")})

            joined = client.post("/api/exams/join", json={"exam_code": code})
            assert joined.status_code == 200, joined.text
            session = joined.json()
            sid = session["id"]
            path = session["task"]["editable"][0]

            saved = client.put(
                f"/api/sessions/{sid}/file",
                json={"path": path, "content": session["files"][path] + f"\n# worker {index}\n", "revision": 0},
            )
            assert saved.status_code == 200, saved.text
            return sid, (time.perf_counter() - t0) * 1000.0

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(run_candidate, range(workers)))
    total_ms = (time.perf_counter() - start) * 1000.0

    session_ids = {sid for sid, _ in results}
    assert len(session_ids) == workers
    # Each worker runs PBKDF2 registration + git init + git commits; allow headroom for Windows process spawning.
    assert total_ms < 25000.0, f"{workers} concurrent joins+saves took {total_ms:.1f}ms (> 25000ms SLA)"


def test_docker_test_queue_concurrency_throughput(isolated_app):
    """Queue must strictly enforce max_concurrent while sustaining high throughput."""
    max_concurrent = 4
    total_jobs = 24
    queue = isolated_app.DockerTestQueue(
        max_concurrent=max_concurrent,
        max_queued=total_jobs,
        wait_timeout=10,
    )

    lock = threading.Lock()
    active = 0
    peak_active = 0

    def worker(idx: int) -> float:
        nonlocal active, peak_active
        sid = f"perf-job-{idx}"
        wait_s = queue.acquire(sid)
        try:
            with lock:
                active += 1
                peak_active = max(peak_active, active)
            time.sleep(0.01)
        finally:
            with lock:
                active -= 1
            queue.release(sid)
        return wait_s

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=12) as pool:
        waits = list(pool.map(worker, range(total_jobs)))
    elapsed = time.perf_counter() - start

    assert len(waits) == total_jobs
    assert peak_active <= max_concurrent
    assert active == 0
    assert elapsed < 5.0, f"Queue throughput too slow: {total_jobs} jobs took {elapsed:.2f}s"


def test_scoring_and_structural_check_throughput(isolated_app):
    """Core pure-Python scoring and AST structural checks should sustain high throughput."""
    sample_code = "from decimal import Decimal\ndef calculate_total(prices, discount_percent=0):\n    return '0.00'\n"
    events = [
        {"id": 1, "type": "tests_ran", "detail": {"passed": 4, "total": 10}},
        {"id": 2, "type": "code_edited", "detail": {}},
        {"id": 3, "type": "agent_prompt", "detail": {"mode": "live"}},
        {"id": 4, "type": "agent_reply", "detail": {"mode": "live"}},
        {"id": 5, "type": "tests_ran", "detail": {"passed": 10, "total": 10}},
    ]
    result = {
        "passed": 10, "total": 10,
        "visible_passed": 4, "visible_total": 4,
        "hidden_passed": 6, "hidden_total": 6,
    }
    task = {"checklist": ["precision", "discount bounds"]}

    iterations = 300
    start = time.perf_counter()
    for _ in range(iterations):
        check = isolated_app.structural_check(sample_code, "calculate_total", "python")
        assert check["status"] == "structural"
        score = isolated_app.score_session(events, result, "Decimal rounding analysis.", task)
        assert score["auto_subtotal"] == 85
    elapsed = time.perf_counter() - start

    ops_per_sec = iterations / max(elapsed, 1e-6)
    assert ops_per_sec >= 100.0, f"Scoring+structural throughput {ops_per_sec:.1f} ops/s below 100 ops/s SLA"
