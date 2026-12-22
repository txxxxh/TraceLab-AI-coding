"""Run the exam workflow against actual local runner images, without paid API calls."""

import shutil
import subprocess

import pytest

from tasks import get_task


REAL_WHICH = shutil.which
SOLUTIONS = {
    "frontend-group-by": """export function groupBy(array, keyFn) {
  return {...Object.groupBy(array, keyFn)};
}
""",
    "backend-slugify": """import re

def slugify(text, max_length=None):
    if max_length is not None and max_length <= 0:
        raise ValueError("invalid length")
    slug = re.sub('[^a-z0-9]+', '-', text.lower()).strip('-')
    return slug[:max_length].rstrip('-')
""",
    "backend-c-sum": """#include <stddef.h>
long long sum_array(const int *values, size_t length) {
    long long total = 0;
    for (size_t i = 0; i < length; ++i) total += values[i];
    return total;
}
""",
    "backend-cpp-unique": """#include <vector>
#include <unordered_set>
std::vector<int> stable_unique(const std::vector<int>& values) {
    std::unordered_set<int> seen;
    std::vector<int> result;
    for (int x : values) if (seen.insert(x).second) result.push_back(x);
    return result;
}
""",
}


@pytest.mark.real_service
@pytest.mark.parametrize("task_id", SOLUTIONS)
def test_docker_exam(task_id, isolated_app, candidate_client, examiner_client, monkeypatch):
    task = get_task(task_id)
    image = task.get("image", isolated_app.PYTHON_RUNNER_IMAGE)
    monkeypatch.setattr(shutil, "which", REAL_WHICH)
    if not shutil.which("docker") or subprocess.run(
        ["docker", "image", "inspect", image], capture_output=True, timeout=15
    ).returncode:
        pytest.skip(f"Docker image unavailable: {image}")

    examiner = examiner_client["client"]
    candidate = candidate_client["client"]
    definition = dict(task, id=f"exam-{task_id}", level="中级")
    created = examiner.post("/api/admin/tasks", json=definition)
    assert created.status_code == 200, created.text
    exam = examiner.post("/api/exams", json={
        "task_id": definition["id"], "duration_minutes": 45, "ai_limit": 2,
    })
    assert exam.status_code == 200, exam.text
    joined = candidate.post("/api/exams/join", json={"exam_code": exam.json()["exam_code"]})
    assert joined.status_code == 200, joined.text
    url = "/api/sessions/" + joined.json()["id"]
    hint = candidate.post(url + "/agent", json={"prompt": "请提示边界条件"})
    assert hint.json()["mode"] == "demo"
    saved = candidate.put(url + "/file", json={
        "path": task["entry"]["file"], "content": SOLUTIONS[task_id],
    })
    assert saved.status_code == 200, saved.text
    result = candidate.post(url + "/tests").json()
    assert result["status"] == "passed", result
    for suite in ("visible", "hidden"):
        assert result[suite + "_passed"] == result[suite + "_total"] > 0

    submitted = candidate.post(url + "/submit").json()
    assert submitted["status"] == "submitted"
    assert set(submitted) == {"status", "score", "final"}
    review = examiner.get(url).json()
    assert review["audit_integrity"] and review["submission_integrity"]
    graded = examiner.post(url + "/grade", json={"quality": 12, "comment": "通过"}).json()
    assert graded["manual_grade_integrity"]
    score = graded["submission"]["score"]
    assert score["total"] == round(score["auto_subtotal"] + 12, 1)
