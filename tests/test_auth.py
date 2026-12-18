"""API key rules: writes need a valid X-API-Key header, reads don't."""
import pytest


def test_missing_key_returns_401(client, bug_payload):
    response = client.post("/bugs", json=bug_payload())
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_api_key"


@pytest.mark.parametrize("key", ["wrong-key", "", "TEST-KEY", "test-key-extra"])
def test_wrong_key_returns_401(client, bug_payload, key):
    response = client.post("/bugs", json=bug_payload(), headers={"X-API-Key": key})
    assert response.status_code == 401
    assert response.json()["error"]["code"] in ("invalid_api_key", "missing_api_key")


def test_rejected_request_stores_nothing(client, bug_payload):
    client.post("/bugs", json=bug_payload(), headers={"X-API-Key": "wrong-key"})
    assert client.get("/bugs").json()["total"] == 0


@pytest.mark.parametrize("method, path, body", [
    ("PATCH", "/bugs/{id}", {"title": "New title here"}),
    ("DELETE", "/bugs/{id}", None),
    ("POST", "/bugs/{id}/transition", {"status": "in_progress"}),
    ("POST", "/bugs/{id}/comments", {"author": "dev", "text": "On it"}),
])
def test_every_write_endpoint_needs_a_key(client, create_bug, method, path, body):
    bug = create_bug()
    response = client.request(method, path.format(id=bug["id"]), json=body)
    assert response.status_code == 401


@pytest.mark.parametrize("path", ["/health", "/bugs", "/bugs/{id}", "/bugs/{id}/comments",
                                  "/bugs/{id}/history", "/stats"])
def test_reads_do_not_need_a_key(client, create_bug, path):
    bug = create_bug()
    assert client.get(path.format(id=bug["id"])).status_code == 200
