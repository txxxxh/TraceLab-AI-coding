import json

import pytest

from tasks.qwen_humaneval import TASK
from workers.train_worker import docker_command, parse_qwen_score, qwen_command


def test_qwen_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAIN_QWEN_ROOT", str(tmp_path))
    job = {"id": "a"*36, "task_id": TASK["id"], "config": TASK["training"],
           "backend": "gpu", "evaluator": TASK["training_evaluator"]}
    train = docker_command(job, tmp_path/"candidate", tmp_path/"output", "qwen:test", "0")
    generate, check = [qwen_command(stage, job, tmp_path, tmp_path, "qwen:test", "0", "worker")
                       for stage in ("generate", "check")]
    for cmd in (train, generate, check):
        assert "--network=none" in cmd and "--read-only" in cmd
    assert "dst=/data,readonly" in str(train) and "/benchmark" not in str(train)
    assert "--gpus" in generate and "dst=/adapter,readonly" in str(generate)
    assert "--gpus" not in check and "dst=/predictions,readonly" in str(check)
    assert all("readonly" in arg for arg in check if arg.startswith("type=bind"))
    for cmd in (generate, check):
        assert "candidate" not in str(cmd) and "dst=/data" not in str(cmd)


def test_evalplus_score():
    result = dict(total=164, plus_pass1=74/164, plus_passed=74, humaneval_pass1=80/164)
    score = parse_qwen_score("log\nRESULT "+json.dumps(result))
    assert score["benchmark_score"] == TASK["training_target"]["threshold"]
    assert score["delta_pp"] == pytest.approx(100/164)
    for changes in (dict(total=163), dict(plus_passed=75), dict(humaneval_pass1=0)):
        with pytest.raises(ValueError):
            parse_qwen_score("RESULT "+json.dumps({**result, **changes}))


def test_qwen_starter(isolated_app):
    from tasks import public_task
    from runners.qwen.starter.dataset import examples

    assert isolated_app.validate_task_definition(TASK)["training"]["backends"] == ["gpu"]
    assert "training_evaluator" not in public_task(TASK)
    assert not any("HumanEvalPlus.jsonl" in v for v in TASK["starter"].values())
    prompt, code = next(examples([{"text": "return three", "code": "def three(): return 3"}]))
    assert "return three" in prompt and "def three" in code


def test_qwen_exam_report_and_scoring(isolated_app, candidate_client, examiner_client):
    candidate, examiner = candidate_client["client"], examiner_client["client"]
    exam = examiner.post("/api/exams", json={"task_id": TASK["id"], "duration_minutes": 240}).json()
    session = candidate.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()
    sid = session["id"]
    assert "training_evaluator" not in session["task"]
    for path in TASK["editable"]:
        assert isolated_app.validate_workspace_path(TASK, path) == path
    url = "/api/sessions/" + sid
    saved = candidate.put(url+"/file", json={"path": "app/report.md", "content": "# Experiment"})
    assert saved.status_code == 200
    assert candidate.post(url+"/training", json={"backend": "cpu"}).status_code == 422
    score = parse_qwen_score("RESULT "+json.dumps(dict(
        total=164, plus_pass1=74/164, plus_passed=74, humaneval_pass1=80/164)))
    with isolated_app.db() as conn:
        conn.execute("""INSERT INTO training_jobs
            (id,session_id,backend,state,created_at,revision,snapshot,config,evaluation)
            VALUES(?,?,?,?,?,?,?,?,?)""", ("qwen-job", sid, "gpu", "completed",
                                           isolated_app.now(), 1, "{}", "{}", json.dumps(score)))
    isolated_app.finalize_submission(sid)
    benchmark = isolated_app.session_view(sid)["submission"]["score"]["benchmark"]
    assert benchmark["job_id"] == "qwen-job"
    assert benchmark["points"] == round(40 * 74 / 164, 1)


def test_multiarith_split_and_judge(tmp_path, monkeypatch):
    from runners.qwen.prepare import clean_multiarith
    from runners.qwen.judge.math_check import score
    from tasks.qwen_multiarith import TASK as math_task

    rows = [{"question": q, "final_ans": "7"} for q in ("A   B", "c d", " C D ")]
    assert list(clean_multiarith(rows, [{"question": " a b "}])) == rows[1:2]
    predictions = {str(i): "7" for i in range(180)}
    predictions.update({"0": "7 pens", "1": "8", "2": " 007 ", "3": "7.0"})
    result = score([rows[0]] * 180, predictions)
    assert result["correct"] == 177 and result["valid"] == 178
    verified = parse_qwen_score("RESULT " + json.dumps(result), math_task["id"])
    assert verified["benchmark_score"] == pytest.approx(100 * 177/180)
    with pytest.raises(ValueError):
        score([rows[0]]*180, {})
    with pytest.raises(ValueError):
        parse_qwen_score("RESULT " + json.dumps(dict(result, total=179)), math_task["id"])
    monkeypatch.setenv("TRAIN_QWEN_ROOT", str(tmp_path))
    job = dict(task_id=math_task["id"], backend="gpu", id="math", config=math_task["training"],
               evaluator=math_task["training_evaluator"])
    train = docker_command(job, tmp_path/"app", tmp_path/"out", "qwen:test", "0")
    assert "math_train" in str(train) and "math_test" not in str(train)
    generate = qwen_command("generate", job, tmp_path, tmp_path, "qwen:test", "0", "worker")
    assert "--multiarith" in generate and "math_test" in str(generate)
    check = qwen_command("check", job, tmp_path, tmp_path, "qwen:test", "0", "worker")
    assert "--gpus" not in check and "math_test" in str(check)


def test_builtin_training_guides():
    from tasks import TASKS
    for task in TASKS:
        if not task.get("training"):
            continue
        guide = task["starter"]["README.md"]
        assert "数据来源" in guide and "app/train.py" in guide, task["id"]
        assert "参考" in guide or "运行与改进" in guide, task["id"]
        assert "README.md" in task["description"]
