import re
import pytest


@pytest.mark.parametrize("name", ["networkx", "markdown", "sqlparse"])
def test_upstream_exam(name, isolated_app, examiner_client, candidate_client):
    task = isolated_app.task_for("upstream-" + name)
    isolated_app.validate_task_definition(task)
    exam = examiner_client["client"].post("/api/exams", json={
        "task_id": task["id"], "duration_minutes": 480,
    })
    assert exam.status_code == 200, exam.text[:200]
    response = candidate_client["client"].post("/api/exams/join", json={
        "exam_code": exam.json()["exam_code"],
    })
    assert response.status_code == 200, response.text[:200]
    session = response.json()
    files = session["files"]
    docs = [body for path, body in files.items() if path.startswith("docs/")]
    assert len(docs) == 5
    assert sum(len(re.findall("[一-鿿]", doc)) for doc in docs) >= 6500
    assert "hidden_tests" not in session["task"]
    assert sum(files[path].count('NotImplementedError("TODO:') for path in task["editable"]) >= 5
    assert "repo/replay.py" in task["editable"]
    for path, source in files.items():
        if path.endswith(".py"):
            compile(source, path, "exec")
    compile(task["hidden_tests"], "hidden", "exec")
