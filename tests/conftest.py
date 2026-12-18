"""Shared test setup (pytest loads this file automatically).

Each test gets a brand-new empty database in a temporary folder,
so tests never depend on each other or on your real bugs.db.
"""
import copy

import pytest
from fastapi.testclient import TestClient

from app import database
from app.main import app

TEST_KEY = "test-key"

VALID_BUG = {
    "title": "Barrier falls too quickly",
    "description": "The barrier is gone before the second minute.",
    "steps_to_reproduce": ["Start a match", "Do not shoot", "Watch the barrier HP"],
    "expected_result": "Barrier lasts most of the match",
    "actual_result": "Barrier HP reaches 0 at 2:31",
    "severity": "major",
    "priority": "high",
    "game_area": "barrier",
    "platform": "web",
    "build_version": "0.1.0",
    "reporter": "qa.tester",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BUGTRACKER_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("BUGTRACKER_API_KEY", TEST_KEY)
    with TestClient(app) as c:
        yield c
    database.close_all()  # release the test database file


@pytest.fixture
def auth():
    """Headers with a valid API key."""
    return {"X-API-Key": TEST_KEY}


@pytest.fixture
def bug_payload():
    """Returns a valid bug body; pass keyword arguments to change fields."""
    def make(**changes):
        body = copy.deepcopy(VALID_BUG)
        body.update(changes)
        return body
    return make


@pytest.fixture
def create_bug(client, auth, bug_payload):
    """Creates a bug through the API and returns the response JSON."""
    def create(**changes):
        response = client.post("/bugs", json=bug_payload(**changes), headers=auth)
        assert response.status_code == 201, response.text
        return response.json()
    return create


def error_fields(response) -> list[str]:
    """Field names listed in a 422 validation error."""
    return [d["field"] for d in response.json()["error"]["details"]]
