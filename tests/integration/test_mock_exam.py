from unittest.mock import patch


def test_mock_exam_is_separate(candidate_client, examiner_client, second_candidate_client, isolated_app):
    student = candidate_client["client"]
    examiner = examiner_client["client"]
    formal = {t["id"] for t in examiner.get("/api/tasks").json()}
    easy = {t["id"] for t in isolated_app.TASKS if t["level"] == "初级"}
    assert easy and easy.isdisjoint(formal)
    assert {t["id"] for t in isolated_app.TASKS} - easy <= formal
    assert examiner.post("/api/mock-exams").status_code == 403
    for task_id in easy:
        assert examiner.post("/api/exams", json={"task_id": task_id}).status_code == 422
    assert not examiner.get("/api/tasks", params={"level": "初级"}).json()
    for role in {t["role"] for t in isolated_app.TASKS}:
        recs = examiner.get("/api/tasks/recommend", params={"role": role}).json()
        assert all(item["task"]["id"] in formal for item in recs)

    with patch.object(isolated_app.secrets, "choice", side_effect=lambda pool: pool[-1]) as pick:
        mock = student.post("/api/mock-exams").json()
        pool, = pick.call_args.args
        assert {t["id"] for t in pool} == easy
        assert mock["task"]["id"] == pool[-1]["id"]
    assert mock["is_mock"] and not mock["exam_code"] and "hidden_tests" not in mock["task"]
    url = "/api/sessions/" + mock["id"]
    assert second_candidate_client["client"].get(url).status_code == 403
    assert examiner.get(url).status_code == 403
    path = mock["task"]["editable"][0]
    assert student.put(url + "/file", json={"path": path, "content": "# practice"}).is_success
    assert student.get(url).json()["files"][path] == "# practice"
    assert student.post(url + "/tests").is_success
    assert student.post(url + "/submit").json()["status"] == "submitted"
    assert examiner.post(url + "/grade", json={"quality": 12}).status_code == 403
    assert not student.get("/api/my/exams").json()
    assert all(row["id"] != mock["id"] for row in examiner.get("/api/sessions").json())
    me = student.get("/api/auth/me").json()
    assert next(u for u in examiner.get("/api/candidates").json() if u["id"] == me["id"])["exam_count"] == 0
    again = student.post("/api/mock-exams").json()
    assert again["id"] != mock["id"] and again["status"] == "active"
    exam = examiner.post("/api/exams", json={"task_id": "backend-config-parse"}).json()
    actual = student.post("/api/exams/join", json={"exam_code": exam["exam_code"]}).json()
    assert not actual["is_mock"] and actual["task"]["id"] == "backend-config-parse"
    assert len(student.get("/api/my/exams").json()) == 1


def test_empty_mock_pool_never_uses_formal_tasks(candidate_client, isolated_app):
    with patch.object(isolated_app, "task_catalog", return_value=[]):
        assert candidate_client["client"].post("/api/mock-exams").status_code == 409
