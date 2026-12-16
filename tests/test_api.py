from fastapi.testclient import TestClient

import api

client = TestClient(api.app)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_submit_requires_api_key_when_one_is_set(monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "secret")
    body = {"command": "python jobs/sleep_job.py 1"}

    assert client.post("/jobs", json=body).status_code == 401
    assert client.post("/jobs", json=body, headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post("/jobs", json=body, headers={"X-API-Key": "secret"}).status_code == 201


def test_no_key_needed_in_local_dev_mode(monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "")
    response = client.post("/jobs", json={"command": "python jobs/sleep_job.py 1"})
    assert response.status_code == 201


def test_only_allowed_commands_are_accepted(monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "")
    monkeypatch.setattr(api, "ALLOWED_PREFIXES", ["python jobs/"])

    ok = client.post("/jobs", json={"command": "python jobs/sleep_job.py 1"})
    assert ok.status_code == 201

    bad = client.post("/jobs", json={"command": "rm -rf /"})
    assert bad.status_code == 400

    sneaky = client.post("/jobs", json={"command": "python jobs/../evil.py"})
    assert sneaky.status_code == 400
