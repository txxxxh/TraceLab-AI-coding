import json
import sqlite3

import httpx
import pytest
from fastapi import HTTPException

from model_manager import CAMPUS, Profiles


URL = "/api/admin/models"


@pytest.fixture
def manager(isolated_app, examiner_client, monkeypatch, tmp_path):
    def connect():
        conn = sqlite3.connect(tmp_path / "test.db", factory=isolated_app.SQLiteConnection)
        conn.row_factory = sqlite3.Row
        return conn

    store = Profiles(connect, isolated_app.APP_SECRET, False)
    monkeypatch.setattr(isolated_app.model_profiles, "db", store.db)
    client = examiner_client["client"]
    uid = client.get("/api/auth/me").json()["id"]
    monkeypatch.setenv("LLM_ADMIN_IDS", uid)
    return client


def test_permissions_and_no_credential_echo(isolated_app, examiner_client, candidate_client, monkeypatch):
    admin = examiner_client["client"]
    student = candidate_client["client"]
    monkeypatch.delenv("LLM_ADMIN_IDS", raising=False)
    assert admin.get("/models").status_code == 200
    assert admin.get(URL).status_code == 403
    assert student.get("/models").status_code == 403
    for client in (student, admin):
        for path in ("", "/check", "/select"):
            assert client.post(URL+path, json={}).status_code == 403
        assert client.delete(URL+"/nope").status_code == 403
    monkeypatch.setenv("LLM_ADMIN_IDS", student.get("/api/auth/me").json()["id"])
    assert student.get(URL).status_code == 403


def test_save_select_edit_and_restore(manager, isolated_app, candidate_client, monkeypatch):
    private = "fake-test-value-only"
    monkeypatch.setenv("LLM_API_KEY", "env-test-key")
    assert manager.get("/api/auth/me").json()["model_admin"]
    assert manager.get(URL).json()["campus"] == CAMPUS
    profile = dict(CAMPUS, base_url=CAMPUS["base_url"]+"/chat/completions/", api_key=private)
    saved = manager.post(URL, json=profile)
    assert saved.status_code == 200 and private not in saved.text
    first = saved.json()["id"]
    assert isolated_app.llm_settings()["api_key"] == "env-test-key"
    manager.post(URL+"/select", json={"id":first}).raise_for_status()
    assert isolated_app.llm_settings()["api_key"] == private
    assert candidate_client["client"].get("/api/health").json()["agent_model"] == CAMPUS["model"]
    assert manager.delete(URL+"/"+first).status_code == 409
    listing = manager.get(URL)
    assert private not in listing.text and "api_key" not in listing.text
    edit = listing.json()["profiles"][0]
    assert edit["base_url"] == CAMPUS["base_url"]
    with isolated_app.model_profiles.db() as conn:
        raw = conn.execute("SELECT * FROM llm_profiles WHERE id=?", (first,)).fetchone()
        assert private not in str(dict(raw))
    reopened = Profiles(isolated_app.model_profiles.db, isolated_app.APP_SECRET, False)
    assert reopened.active()["api_key"] == private
    wrong = Profiles(isolated_app.model_profiles.db, b"different", False)
    with pytest.raises(HTTPException, match="解密"):
        wrong.active()
    manager.post(URL, json=dict(edit, temperature=0)).raise_for_status()
    assert isolated_app.llm_settings()["temperature"] == 0
    assert isolated_app.llm_settings()["api_key"] == private
    for suffix in ("", "/check"):
        response = manager.post(URL+suffix, json=dict(edit,base_url="https://other.invalid/v1"))
        assert response.status_code == 422 and private not in response.text
    second = manager.post(URL, json=dict(profile, api_key="other-test-token",
                                         model="test-model", activate=True)).json()["id"]
    assert isolated_app.llm_settings()["model"] == "test-model"
    assert manager.delete(URL+"/"+first).status_code == 200
    manager.post(URL+"/select",json={"id":""}).raise_for_status()
    assert isolated_app.llm_settings()["api_key"] == "env-test-key"
    assert manager.delete(URL+"/"+second).status_code == 200


@pytest.mark.parametrize("field,value", [
    ("temperature", 5), ("repetition_penalty", -0.1), ("temperature", True),
    ("base_url", "https://name:pw@example.org"), ("base_url", "http://example.org"),
    ("base_url", "https://example.org?token=secret"), ("base_url", "https://example.org/#x"),
    ("api_key", "Bearer do-not-repeat"), ("model", "bad\nmodel"),
])
def test_validate(manager, field, value):
    response = manager.post(URL, json={**CAMPUS, "api_key":"do-not-repeat", field:value})
    assert response.status_code == 422 and "do-not-repeat" not in response.text


def test_check_uses_draft_and_never_publishes_keys(manager, isolated_app, monkeypatch):
    seen = []
    original = httpx.AsyncClient

    def handler(request):
        assert str(request.url) == CAMPUS["base_url"]+"/chat/completions"
        assert request.headers["authorization"] == "Bearer test-only"
        data = json.loads(request.content)
        assert data["temperature"] == 0.6 and data["repetition_penalty"] == 1.2
        assert "stream_options" not in data
        seen.append(data)
        if not data["stream"]:
            return httpx.Response(200, json={"choices":[{"message":{"content":"OK"}}]})
        content = '{"action":"finish_task","arguments":{"summary":"OK"}}' if "response_format" in data else "OK"
        event = json.dumps({"choices":[{"delta":{"content":content}}]})
        return httpx.Response(200, text="data: "+event+"\n\ndata: [DONE]\n\n")

    def client(**kwargs):
        assert not kwargs["trust_env"] and not kwargs["follow_redirects"]
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx,"AsyncClient",client)
    r = manager.post(URL+"/check",json=dict(CAMPUS,api_key="test-only"))
    assert r.json()["ok"] is True and len(seen) == 3
    assert "test-only" not in r.text
    assert isolated_app.agent_mode() == "demo"
    assert manager.get(URL).json()["profiles"] == []


def test_failed_check_sanitized(manager, monkeypatch):
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(**kw, transport=httpx.MockTransport(
        lambda request: httpx.Response(401, text="do-not-repeat"))))
    r = manager.post(URL+"/check", json=dict(CAMPUS,api_key="do-not-repeat"))
    assert r.json()["ok"] is False and len(r.json()["checks"]) == 1
    assert "401" in r.text and "do-not-repeat" not in r.text
