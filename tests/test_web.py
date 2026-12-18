"""The web page is served, and /workflow tells clients the same rules /transition enforces."""
import pytest

from app import workflow
from app.models import Status


def test_home_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Sphere Defense" in response.text


@pytest.mark.parametrize("path, content_type", [
    ("/static/app.js", "javascript"),
    ("/static/styles.css", "text/css"),
])
def test_page_assets_are_served(client, path, content_type):
    response = client.get(path)
    assert response.status_code == 200
    assert content_type in response.headers["content-type"]


def test_missing_asset_uses_error_format(client):
    response = client.get("/static/nope.js")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_page_is_not_listed_in_api_docs(client):
    assert "/" not in client.get("/openapi.json").json()["paths"]


def test_workflow_matches_the_rules(client):
    rules = client.get("/workflow").json()

    for status in Status:
        expected = {s.value for s in workflow.allowed_next(status)}
        assert set(rules["transitions"][status.value]) == expected
    assert set(rules["note_required"]) == {s.value for s in workflow.NOTE_REQUIRED}


def test_page_can_read_enums_from_schema(client):
    """app.js reads allowed values from /openapi.json; make sure they're there."""
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    for name in ("Status", "Severity", "Priority", "GameArea", "Platform"):
        assert schemas[name]["enum"], name
