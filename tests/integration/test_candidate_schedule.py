from datetime import datetime, timedelta, timezone


def test_candidate_schedule(candidate_client, second_candidate_client, examiner_client, isolated_app):
    client = candidate_client["client"]
    other = second_candidate_client["client"]
    examiner = examiner_client["client"]
    uid = client.get("/api/auth/me").json()["id"]

    def create(**kw):
        body = dict(task_id="backend-config-parse", candidate_user_ids=[uid], **kw)
        response = examiner.post("/api/exams", json=body)
        assert response.status_code == 200
        return response.json()

    now = datetime.now(timezone.utc)
    upcoming = create(valid_from=(now + timedelta(hours=1)).isoformat())
    expired = create(valid_until=(now - timedelta(hours=1)).isoformat())
    ready = create()
    another = create()
    revoked = create()
    examiner.post(f"/api/exams/{revoked['id']}/control", json={"action": "revoke"})
    assert other.get("/api/my/exams").json() == []
    rows = client.get("/api/my/exams").json()
    states = {r["id"]: r["status"] for r in rows}
    assert states == {upcoming["id"]: "upcoming", expired["id"]: "expired",
                      ready["id"]: "available", another["id"]: "available", revoked["id"]: "revoked"}
    assert all("exam_code" not in row and "task_title" not in row for row in rows)

    def join(exam, target):
        return client.post("/api/exams/join", json={"exam_code": exam["exam_code"], "schedule_id": target})

    assert join(upcoming, upcoming["id"]).status_code == 403
    assert join(expired, expired["id"]).status_code == 410
    assert join(revoked, revoked["id"]).status_code == 410
    assert join(another, ready["id"]).status_code == 403
    attempt = join(ready, ready["id"]).json()
    sid = attempt["id"]
    path = f"/api/sessions/{sid}"
    assert client.post(f"/api/my/exams/{sid}/leave").is_success
    assert client.get(path).status_code == 403
    assert join(another, sid).status_code == 403
    assert join(ready, sid).json()["deadline_at"] == attempt["deadline_at"]
    assert join(ready, ready["id"]).status_code == 409
    assert examiner.post(f"/api/exams/{sid}/control", json={"action": "pause"}).is_success
    assert join(ready, sid).status_code == 409
    assert examiner.post(f"/api/exams/{sid}/control", json={"action": "resume"}).is_success
    score = f"/api/my/exams/{sid}/score"
    assert client.get(score).status_code == 409
    result = client.post(path + "/submit").json()
    assert set(result) == {"status", "score", "final"} and result["final"] is False
    assert client.get(path).json() == client.post(path + "/submit").json() == result
    for suffix in ["/versions", "/versions/abc?path=x", "/asset?path=README.md"]:
        assert client.get(path + suffix).status_code == 409
    assert other.get(score).status_code == 403
    assert join(ready, sid).status_code == 409
    assert "files" in examiner.get(path).json()
    assert examiner.post(path + "/grade", json={"quality": 11, "comment": "private"}).is_success
    assert client.get(score).json() == {"status": "submitted", "score": result["score"] + 11, "final": True}
    records = [r for r in client.get("/api/my/exams").json() if r["exam_id"] == ready["id"]]
    assert len(records) == 1 and records[0]["status"] == "submitted"


def test_repeat_attempt_window(candidate_client, examiner_client, isolated_app):
    student = candidate_client["client"]
    uid = student.get("/api/auth/me").json()["id"]
    exam = examiner_client["client"].post("/api/exams", json={
        "candidate_user_ids": [uid], "max_attempts": 2, "task_id": "backend-config-parse",
    }).json()
    join = {"exam_code": exam["exam_code"], "schedule_id": exam["id"]}
    first = student.post("/api/exams/join", json=join).json()
    student.post(f"/api/sessions/{first['id']}/submit")
    rows = student.get("/api/my/exams").json()
    assert {(r["status"], r["attempt"]) for r in rows} == {("submitted", 1), ("available", 2)}
    second = student.post("/api/exams/join", json=join).json()
    assert second["id"] != first["id"]
    with isolated_app.db() as conn:
        conn.execute("UPDATE sessions SET valid_until=? WHERE id=?", ("2020-01-01T00:00:00+00:00", exam["id"]))
    join["schedule_id"] = second["id"]
    assert student.post("/api/exams/join", json=join).status_code == 410
    assert {r["status"] for r in student.get("/api/my/exams").json()} == {"submitted", "expired"}
