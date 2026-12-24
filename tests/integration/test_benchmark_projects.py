import json
import re
import pytest


@pytest.mark.parametrize("slug", ["factor", "retrieval", "stock", "scheduler"])
def test_project_submission(slug, isolated_app, candidate_client, examiner_client, tmp_path, monkeypatch):
    server = isolated_app
    examiner, candidate = examiner_client["client"], candidate_client["client"]
    task = server.task_for("lab-" + slug)
    server.validate_task_definition(task)
    exam = examiner.post("/api/exams", json={"task_id": task["id"], "duration_minutes": 420}).json()
    session = candidate.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()
    assert "training_evaluator" not in session["task"]
    assert len(session["files"]["README.md"]) > 3000
    assert "大型工程" in session["task"]["title"]
    assert "大型工程" in session["task"]["tags"]
    docs = [source for path, source in session["files"].items() if path.startswith("docs/")]
    assert len(docs) >= 3
    assert sum(len(re.findall(r"[\u4e00-\u9fff]", doc)) for doc in docs) >= 4000
    for path, source in session["files"].items():
        if path.endswith(".py"):
            compile(source, path, "exec")
    compile(task["hidden_tests"], "hidden", "exec")
    monkeypatch.setenv("TRAIN_MODEL_DIR", str(tmp_path))
    monkeypatch.setenv("TRAIN_SCORE_DIR", str(tmp_path))
    policy = tmp_path / "policy.json"
    policy.write_text("[[0,-1,0.5,null]]")
    exec(task["training_evaluator"], {})
    verified = (tmp_path / "verified_metrics.json").read_text()
    value = json.loads(verified)["benchmark_score"]
    assert 0 <= value <= 100
    policy.write_text("[[8,-1,1,null]]")
    with pytest.raises(ValueError):
        exec(task["training_evaluator"], {})
    sid = session["id"]
    with server.db() as conn:
        for rev, metrics in [(0, verified), (1, '{"benchmark_score":100}')]:
            conn.execute("""INSERT INTO training_jobs
                (id,session_id,backend,state,created_at,revision,snapshot,config,evaluation)
                VALUES(?,?,?,?,?,?,?,?,?)""", (sid+str(rev), sid, "cpu", "completed",
                                              server.now(), rev, "{}", "{}", metrics))
    server.finalize_submission(sid)
    score = server.session_view(sid)["submission"]["score"]
    assert score["benchmark"]["job_id"] == sid+"0"
    assert score["result"] == round(value*.4, 1)
