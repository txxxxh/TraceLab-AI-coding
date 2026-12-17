def test_fixture_uses_sandboxed_dependencies(isolated_app):
    assert not isolated_app.USING_POSTGRES
    assert isolated_app.TEST_QUEUE_BACKEND == "memory"
    assert isolated_app.REPO_ROOT.parent == isolated_app.DB_PATH.parent
    assert isolated_app.llm_settings()["api_key"] == ""



def test_isolated_clients_have_private_sessions(candidate_client, second_candidate_client):
    first = candidate_client["client"]
    second = second_candidate_client["client"]

    first_session = first.post("/api/sessions")
    second_session = second.post("/api/sessions")

    assert first_session.status_code == 200
    assert second_session.status_code == 200
    first_id = first_session.json()["id"]
    second_id = second_session.json()["id"]
    assert first_id != second_id

    assert first.get(f"/api/sessions/{first_id}").status_code == 200
    assert second.get(f"/api/sessions/{second_id}").status_code == 200
    assert first.get(f"/api/sessions/{second_id}").status_code == 403
    assert second.get(f"/api/sessions/{first_id}").status_code == 403

    assert [item["id"] for item in first.get("/api/my/exams").json()] == [first_id]
    assert [item["id"] for item in second.get("/api/my/exams").json()] == [second_id]


def test_examiner_registration_and_csrf_fixture(examiner_client):
    client = examiner_client["client"]
    assert client.get("/api/auth/me").json()["role"] == "examiner"
    assert examiner_client["csrf"] == client.cookies.get("tracelab_csrf")
    response = client.post("/api/exams", json={"task_id": "backend-config-parse"})
    assert response.status_code == 200
