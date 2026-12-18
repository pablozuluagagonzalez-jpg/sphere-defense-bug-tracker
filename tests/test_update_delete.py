"""PATCH /bugs/{id} and DELETE /bugs/{id}."""
import pytest


def test_patch_changes_only_sent_fields(client, auth, create_bug):
    bug = create_bug()

    response = client.patch(f"/bugs/{bug['id']}", json={"severity": "critical", "assignee": "dev.one"}, headers=auth)

    assert response.status_code == 200
    updated = response.json()
    assert updated["severity"] == "critical"
    assert updated["assignee"] == "dev.one"
    assert updated["title"] == bug["title"]            # untouched
    assert updated["created_at"] == bug["created_at"]  # never changes
    assert updated["updated_at"] >= bug["updated_at"]


def test_patch_is_saved(client, auth, create_bug):
    bug = create_bug()
    client.patch(f"/bugs/{bug['id']}", json={"title": "Renamed bug title"}, headers=auth)
    assert client.get(f"/bugs/{bug['id']}").json()["title"] == "Renamed bug title"


def test_assignee_can_be_cleared(client, auth, create_bug):
    bug = create_bug(assignee="dev.one")
    response = client.patch(f"/bugs/{bug['id']}", json={"assignee": None}, headers=auth)
    assert response.json()["assignee"] is None


def test_empty_patch_returns_422(client, auth, create_bug):
    bug = create_bug()
    response = client.patch(f"/bugs/{bug['id']}", json={}, headers=auth)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "empty_update"


@pytest.mark.parametrize("body", [
    {"title": None},             # required field can't be nulled
    {"title": "abc"},            # too short
    {"severity": "blocker"},     # unknown value
    {"status": "closed"},        # status only changes through /transition
    {"reporter": "someone"},     # the reporter can't be rewritten
    {"id": 99},
])
def test_invalid_patch_returns_422(client, auth, create_bug, body):
    bug = create_bug()
    response = client.patch(f"/bugs/{bug['id']}", json=body, headers=auth)
    assert response.status_code == 422
    assert client.get(f"/bugs/{bug['id']}").json() == bug  # nothing changed


def test_patch_missing_bug_returns_404(client, auth):
    response = client.patch("/bugs/9999", json={"title": "Does not matter"}, headers=auth)
    assert response.status_code == 404


def test_delete_removes_bug(client, auth, create_bug):
    bug = create_bug()

    response = client.delete(f"/bugs/{bug['id']}", headers=auth)

    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/bugs/{bug['id']}").status_code == 404


def test_delete_twice_returns_404(client, auth, create_bug):
    bug = create_bug()
    client.delete(f"/bugs/{bug['id']}", headers=auth)
    assert client.delete(f"/bugs/{bug['id']}", headers=auth).status_code == 404


def test_ids_are_not_reused_after_delete(client, auth, create_bug):
    first = create_bug()
    client.delete(f"/bugs/{first['id']}", headers=auth)
    assert create_bug()["id"] != first["id"]
