"""POST /bugs/{id}/transition and GET /bugs/{id}/history: the bug life cycle."""
import pytest

from app import workflow
from app.models import Status


def move(client, auth, bug_id, status, note=None):
    body = {"status": status}
    if note is not None:
        body["note"] = note
    return client.post(f"/bugs/{bug_id}/transition", json=body, headers=auth)


def test_full_happy_path(client, auth, create_bug):
    bug = create_bug()
    for status in ("in_progress", "fixed", "verified", "closed"):
        response = move(client, auth, bug["id"], status)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == status

    history = client.get(f"/bugs/{bug['id']}/history").json()
    assert [(h["from_status"], h["to_status"]) for h in history] == [
        (None, "new"),
        ("new", "in_progress"),
        ("in_progress", "fixed"),
        ("fixed", "verified"),
        ("verified", "closed"),
    ]


def test_skipping_a_step_returns_409(client, auth, create_bug):
    bug = create_bug()

    response = move(client, auth, bug["id"], "closed")

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "invalid_transition"
    assert error["details"] == {"from": "new", "to": "closed", "allowed": ["in_progress", "wont_fix"]}
    assert client.get(f"/bugs/{bug['id']}").json()["status"] == "new"  # unchanged


def test_same_status_returns_409(client, auth, create_bug):
    bug = create_bug()
    assert move(client, auth, bug["id"], "new").status_code == 409


@pytest.mark.parametrize("target", ["wont_fix"])
def test_note_required_for_wont_fix(client, auth, create_bug, target):
    bug = create_bug()
    assert move(client, auth, bug["id"], target).status_code == 422
    assert move(client, auth, bug["id"], target, note="   ").status_code == 422  # blank counts as missing
    assert move(client, auth, bug["id"], target, note="Works as designed").status_code == 200


def test_reopen_needs_note_and_is_recorded(client, auth, create_bug):
    bug = create_bug()
    for status in ("in_progress", "fixed"):
        move(client, auth, bug["id"], status)

    assert move(client, auth, bug["id"], "reopened").json()["error"]["code"] == "note_required"
    assert move(client, auth, bug["id"], "reopened", note="Still magenta on Safari").status_code == 200

    last = client.get(f"/bugs/{bug['id']}/history").json()[-1]
    assert last["to_status"] == "reopened"
    assert last["note"] == "Still magenta on Safari"


def test_unknown_status_returns_422(client, auth, create_bug):
    bug = create_bug()
    assert move(client, auth, bug["id"], "done").status_code == 422


def test_transition_missing_bug_returns_404(client, auth):
    assert move(client, auth, 9999, "in_progress").status_code == 404


# Check the whole transition table: every pair of statuses either works or returns 409.
def walk_to(client, auth, bug_id, status):
    paths = {
        "new": [],
        "in_progress": ["in_progress"],
        "fixed": ["in_progress", "fixed"],
        "verified": ["in_progress", "fixed", "verified"],
        "closed": ["in_progress", "fixed", "verified", "closed"],
        "reopened": ["in_progress", "fixed", "reopened"],
        "wont_fix": ["wont_fix"],
    }
    for step in paths[status]:
        assert move(client, auth, bug_id, step, note="setup").status_code == 200


@pytest.mark.parametrize("start", [s.value for s in Status])
@pytest.mark.parametrize("target", [s.value for s in Status])
def test_transition_table(client, auth, create_bug, start, target):
    bug = create_bug()
    walk_to(client, auth, bug["id"], start)

    response = move(client, auth, bug["id"], target, note="reason")

    expected = 200 if workflow.can_move(Status(start), Status(target)) else 409
    assert response.status_code == expected
