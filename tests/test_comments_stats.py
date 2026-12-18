"""Comments on bugs, and the /stats summary."""
import pytest


def test_add_and_list_comments(client, auth, create_bug):
    bug = create_bug()

    first = client.post(f"/bugs/{bug['id']}/comments", json={"author": "dev.one", "text": "Looking into it"}, headers=auth)
    client.post(f"/bugs/{bug['id']}/comments", json={"author": "qa.tester", "text": "Also on Firefox"}, headers=auth)

    assert first.status_code == 201
    assert first.json()["bug_id"] == bug["id"]
    comments = client.get(f"/bugs/{bug['id']}/comments").json()
    assert [c["text"] for c in comments] == ["Looking into it", "Also on Firefox"]


@pytest.mark.parametrize("body", [
    {"author": "dev.one"},
    {"author": "dev.one", "text": ""},
    {"author": "dev.one", "text": "x" * 1001},
    {"author": "d", "text": "Too short author"},
])
def test_invalid_comment_returns_422(client, auth, create_bug, body):
    bug = create_bug()
    assert client.post(f"/bugs/{bug['id']}/comments", json=body, headers=auth).status_code == 422


def test_comment_on_missing_bug_returns_404(client, auth):
    response = client.post("/bugs/9999/comments", json={"author": "dev.one", "text": "Hello"}, headers=auth)
    assert response.status_code == 404


def test_comments_are_kept_per_bug(client, auth, create_bug):
    a, b = create_bug(), create_bug()
    client.post(f"/bugs/{a['id']}/comments", json={"author": "dev.one", "text": "Only on A"}, headers=auth)
    assert client.get(f"/bugs/{b['id']}/comments").json() == []


def test_stats_on_empty_database(client):
    stats = client.get("/stats").json()
    assert stats["total"] == 0
    assert stats["open"] == 0
    assert set(stats["by_severity"]) == {"critical", "major", "minor", "trivial"}
    assert all(count == 0 for count in stats["by_status"].values())


def test_stats_counts(client, auth, create_bug):
    create_bug(severity="critical")
    closed = create_bug(severity="critical")
    create_bug(severity="minor", game_area="camera")
    for status in ("in_progress", "fixed", "verified", "closed"):
        client.post(f"/bugs/{closed['id']}/transition", json={"status": status}, headers=auth)

    stats = client.get("/stats").json()

    assert stats["total"] == 3
    assert stats["open"] == 2
    assert stats["open_critical"] == 1
    assert stats["by_status"]["closed"] == 1
    assert stats["by_severity"]["critical"] == 2
    assert stats["by_game_area"]["camera"] == 1
