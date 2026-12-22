import re

import pytest


@pytest.mark.parametrize("slug,vendor", [("tinydb", "tinydb"), ("click", "click"), ("lark", "lark")])
def test_large_project_snapshot(slug, vendor, isolated_app, examiner_client, candidate_client):
    task = isolated_app.task_for("engineering-" + slug)
    isolated_app.validate_task_definition(task)
    assert "大型工程" in task["title"] and "大型工程" in task["tags"]
    exam = examiner_client["client"].post("/api/exams", json={
        "task_id": task["id"], "duration_minutes": task["duration_minutes"],
    }).json()
    session = candidate_client["client"].post("/api/exams/join", json={
        "exam_code": exam["exam_code"],
    }).json()
    files = session["files"]
    assert len([path for path in files if path.startswith(vendor + "/")]) >= 10
    assert len([path for path in task["editable"] if path.endswith(".py")]) >= 7
    docs = [source for path, source in files.items() if path.startswith("docs/")]
    assert len(docs) >= 4
    assert sum(len(re.findall(r"[\u4e00-\u9fff]", doc)) for doc in docs) >= 4000
    assert "hidden_tests" not in session["task"]
    for path, source in files.items():
        if path.endswith(".py"):
            compile(source, path, "exec")
    compile(task["hidden_tests"], "hidden", "exec")
