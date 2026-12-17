def test_benchmark_requires_verified_evaluation(isolated_app):
    task = {"training_target": {"metric": "benchmark_score"}}
    result = dict(total=4, passed=3, visible_total=2, visible_passed=2,
                  hidden_total=2, hidden_passed=1, benchmark_score=100)
    score = isolated_app.score_session
    assert score([], result, "", task)["result"] == 14
    job = {"id": "verified", "evaluation": '{"benchmark_score":75}'}
    graded = score([], result, "", task, job)
    assert graded["result"] == 36.5
    assert graded["benchmark"]["job_id"] == "verified"
    assert score([], result, "", {})["result"] == 35
