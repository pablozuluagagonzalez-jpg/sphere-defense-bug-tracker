"""GET /bugs and GET /bugs/{id}: reading, filtering, searching, sorting and paging."""
import pytest


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_get_bug_by_id(client, create_bug):
    created = create_bug()
    response = client.get(f"/bugs/{created['id']}")
    assert response.status_code == 200
    assert response.json() == created


def test_get_missing_bug_returns_404(client):
    response = client.get("/bugs/9999")
    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "bug_not_found", "message": "Bug 9999 does not exist", "details": None}
    }


@pytest.mark.parametrize("bad_id", ["abc", "0", "-1", "1.5"])
def test_invalid_id_returns_422(client, bad_id):
    assert client.get(f"/bugs/{bad_id}").status_code == 422


def test_unknown_route_uses_error_format(client):
    response = client.get("/bugz")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_empty_list(client):
    assert client.get("/bugs").json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_filters(client, create_bug):
    create_bug(severity="critical", game_area="barrier")
    create_bug(severity="minor", game_area="camera")
    create_bug(severity="critical", game_area="weapon", assignee="dev.one")

    assert client.get("/bugs?severity=critical").json()["total"] == 2
    assert client.get("/bugs?game_area=camera").json()["total"] == 1
    assert client.get("/bugs?severity=critical&game_area=weapon").json()["total"] == 1
    assert client.get("/bugs?assignee=dev.one").json()["total"] == 1
    assert client.get("/bugs?status=closed").json()["total"] == 0


def test_invalid_filter_value_returns_422(client):
    response = client.get("/bugs?severity=blocker")
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["location"] == "query"


def test_search_title_and_description(client, create_bug):
    create_bug(title="Magenta shapes in web build")
    create_bug(title="Barrier issue", description="Looks MAGENTA after loading")
    create_bug(title="Camera too far away")

    assert client.get("/bugs?search=magenta").json()["total"] == 2  # case-insensitive


def test_search_wildcards_are_literal(client, create_bug):
    create_bug(title="Shots drop at 100% heat")
    create_bug(title="Shots drop at 1000 kills")
    assert client.get("/bugs?search=100%25").json()["total"] == 1  # %25 is "%" in a URL


def test_search_needs_two_characters(client):
    assert client.get("/bugs?search=a").status_code == 422


def test_sort_by_severity(client, create_bug):
    for sev in ("minor", "critical", "trivial", "major"):
        create_bug(severity=sev)

    items = client.get("/bugs?sort=severity&order=desc").json()["items"]
    assert [b["severity"] for b in items] == ["critical", "major", "minor", "trivial"]


def test_default_order_is_newest_first(client, create_bug):
    first, second = create_bug(), create_bug()
    ids = [b["id"] for b in client.get("/bugs").json()["items"]]
    assert ids == [second["id"], first["id"]]


def test_paging(client, create_bug):
    for i in range(5):
        create_bug(title=f"Bug number {i}")

    page = client.get("/bugs?limit=2&offset=2&sort=created_at&order=asc").json()
    assert page["total"] == 5
    assert page["limit"] == 2 and page["offset"] == 2
    assert [b["title"] for b in page["items"]] == ["Bug number 2", "Bug number 3"]

    past_end = client.get("/bugs?offset=50").json()
    assert past_end["items"] == [] and past_end["total"] == 5


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "limit=ten", "sort=reporter", "order=up"])
def test_invalid_paging_or_sorting_returns_422(client, query):
    assert client.get(f"/bugs?{query}").status_code == 422
