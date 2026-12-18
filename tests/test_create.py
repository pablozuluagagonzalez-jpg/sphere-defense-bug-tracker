"""POST /bugs: creating bug reports, including boundary and negative tests."""
import pytest

from conftest import error_fields


def test_create_returns_201_with_stored_bug(client, auth, bug_payload):
    response = client.post("/bugs", json=bug_payload(), headers=auth)

    assert response.status_code == 201
    bug = response.json()
    assert bug["id"] > 0
    assert bug["title"] == "Barrier falls too quickly"
    assert bug["status"] == "new"  # every new bug starts as "new"
    assert bug["assignee"] is None
    assert bug["created_at"] == bug["updated_at"]
    assert response.headers["Location"] == f"/bugs/{bug['id']}"


def test_optional_fields_get_defaults(client, auth, bug_payload):
    body = bug_payload()
    for field in ("description", "priority", "platform"):
        del body[field]

    bug = client.post("/bugs", json=body, headers=auth).json()

    assert bug["description"] == ""
    assert bug["priority"] == "medium"
    assert bug["platform"] == "web"


def test_text_is_trimmed(client, auth, bug_payload):
    bug = client.post("/bugs", json=bug_payload(title="   Padded title   "), headers=auth).json()
    assert bug["title"] == "Padded title"


def test_game_state_is_stored(client, auth, bug_payload):
    state = {"time_left_seconds": 151, "player_hp": 29, "barrier_hp": 0, "kills": 9, "enemies_alive": 40}
    bug = client.post("/bugs", json=bug_payload(game_state=state), headers=auth).json()
    assert bug["game_state"] == state


@pytest.mark.parametrize("field", [
    "title", "steps_to_reproduce", "expected_result", "actual_result",
    "severity", "game_area", "build_version", "reporter",
])
def test_missing_required_field_is_rejected(client, auth, bug_payload, field):
    body = bug_payload()
    del body[field]

    response = client.post("/bugs", json=body, headers=auth)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert field in error_fields(response)


# Boundary value analysis: test just inside and just outside each limit.
@pytest.mark.parametrize("length, expected", [(4, 422), (5, 201), (120, 201), (121, 422)])
def test_title_length_limits(client, auth, bug_payload, length, expected):
    response = client.post("/bugs", json=bug_payload(title="x" * length), headers=auth)
    assert response.status_code == expected


@pytest.mark.parametrize("field, value", [
    ("severity", "blocker"),
    ("priority", "urgent"),
    ("game_area", "graphics"),
    ("platform", "playstation"),
    ("severity", "MAJOR"),  # values are case-sensitive
])
def test_unknown_enum_value_is_rejected(client, auth, bug_payload, field, value):
    response = client.post("/bugs", json=bug_payload(**{field: value}), headers=auth)
    assert response.status_code == 422
    assert field in error_fields(response)


@pytest.mark.parametrize("version, expected", [
    ("0.1.0", 201), ("10.20.30", 201),
    ("1.0", 422), ("v1.0.0", 422), ("1.0.0-beta", 422), ("", 422),
])
def test_build_version_format(client, auth, bug_payload, version, expected):
    response = client.post("/bugs", json=bug_payload(build_version=version), headers=auth)
    assert response.status_code == expected


@pytest.mark.parametrize("state, expected", [
    ({"player_hp": 30}, 201), ({"player_hp": 31}, 422), ({"player_hp": -1}, 422),
    ({"barrier_hp": 150}, 201), ({"barrier_hp": 151}, 422),
    ({"time_left_seconds": 180}, 201), ({"time_left_seconds": 180.5}, 422),
    ({"enemies_alive": 151}, 422),
    ({"ammo": 10}, 422),  # unknown key
])
def test_game_state_follows_game_rules(client, auth, bug_payload, state, expected):
    response = client.post("/bugs", json=bug_payload(game_state=state), headers=auth)
    assert response.status_code == expected


@pytest.mark.parametrize("steps", [[], ["   "], ["ok", ""], ["step"] * 21])
def test_invalid_steps_are_rejected(client, auth, bug_payload, steps):
    response = client.post("/bugs", json=bug_payload(steps_to_reproduce=steps), headers=auth)
    assert response.status_code == 422


def test_unknown_field_is_rejected(client, auth, bug_payload):
    response = client.post("/bugs", json=bug_payload(status="closed"), headers=auth)
    assert response.status_code == 422
    assert "status" in error_fields(response)


def test_wrong_type_is_rejected(client, auth, bug_payload):
    response = client.post("/bugs", json=bug_payload(steps_to_reproduce="Start a match"), headers=auth)
    assert response.status_code == 422


def test_body_that_is_not_json_is_rejected(client, auth):
    response = client.post("/bugs", content="title=hello", headers={**auth, "Content-Type": "application/json"})
    assert response.status_code == 422
