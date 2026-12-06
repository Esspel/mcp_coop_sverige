import pytest
import httpx

from coop_mcp.coop_api import CoopAPIClient, CoopAPIError


def make_client():
    return CoopAPIClient("test-key")


def test_missing_key():
    with pytest.raises(CoopAPIError):
        CoopAPIClient("")


def test_search_401(monkeypatch):
    client = make_client()

    class FakeResponse:
        status_code = 401
        def raise_for_status(self):
            raise httpx.HTTPStatusError("Unauthorized", request=None, response=None)
        def json(self):
            return {}

    monkeypatch.setattr(client._client, "post", lambda *a, **k: FakeResponse())
    with pytest.raises(CoopAPIError):
        client.search()


def test_categories_from_facets():
    client = make_client()
    data = {"results": {"facets": [{"values": [{"name": "Pannkakor"}, {"name": "Pasta"}, {"name": "Pannkakor"}]}]}}
    cats = client.extract_categories(data)
    assert cats == ["Pannkakor", "Pasta"]


def test_apply_must_filter_all_conditions_must_match():
    client = make_client()
    data = {
        "results": {
            "count": 4,
            "items": [
                {"id": 1, "categories": ["Middag", "Vegetariskt"]},
                {"id": 2, "categories": ["Middag"]},
                {"id": 3, "categories": ["Vegetariskt"]},
                {"id": 4, "categories": ["Frukost"]},
            ],
        }
    }
    result = client._apply_must_filter(
        data,
        [
            {"attributeName": "categories", "values": ["Middag"]},
            {"attributeName": "categories", "values": ["Vegetariskt"]},
        ],
    )
    items = result["results"]["items"]
    assert len(items) == 1
    assert items[0]["id"] == 1


def test_apply_should_filter_ranks_by_match_count():
    """Should filter ranks items by how many conditions they match (contextual relevance)."""
    client = make_client()
    data = {
        "results": {
            "count": 4,
            "items": [
                {"id": 1, "categories": ["Middag", "Vegetariskt"]},
                {"id": 2, "categories": ["Middag"]},
                {"id": 3, "categories": ["Vegetariskt"]},
                {"id": 4, "categories": ["Frukost"]},
            ],
        }
    }
    result = client._apply_should_filter(
        data,
        [
            {"attributeName": "categories", "values": ["Middag"]},
            {"attributeName": "categories", "values": ["Vegetariskt"]},
        ],
    )
    items = result["results"]["items"]
    # Recipe 1 matches both (score 2), Recipe 2 matches Middag (score 1),
    # Recipe 3 matches Vegetariskt (score 1), Recipe 4 matches none (score 0)
    # Order: 1 first (highest score), then 2 and 3, then 4 last
    assert len(items) == 4
    assert items[0]["id"] == 1  # matches both should conditions
    assert items[-1]["id"] == 4  # matches none


def test_apply_must_not_filter_no_condition_matches():
    client = make_client()
    data = {
        "results": {
            "count": 4,
            "items": [
                {"id": 1, "categories": ["Middag"]},
                {"id": 2, "categories": ["Nötter"]},
                {"id": 3, "categories": ["Frukost"]},
                {"id": 4, "categories": ["Nötter", "Laktosfritt"]},
            ],
        }
    }
    result = client._apply_must_not_filter(
        data,
        [{"attributeName": "categories", "values": ["Nötter"]}],
    )
    items = result["results"]["items"]
    ids = {item["id"] for item in items}
    assert ids == {1, 3}


def test_apply_must_filter_with_string_attribute_value():
    client = make_client()
    data = {
        "results": {
            "count": 3,
            "items": [
                {"id": 1, "difficulty": "Enkel"},
                {"id": 2, "difficulty": "Medel"},
                {"id": 3, "difficulty": "Avancerad"},
            ],
        }
    }
    result = client._apply_must_filter(
        data,
        [{"attributeName": "difficulty", "values": ["Medel"]}],
    )
    items = result["results"]["items"]
    assert len(items) == 1
    assert items[0]["id"] == 2


def test_apply_must_filter_empty_values_matches_nothing():
    client = make_client()
    data = {
        "results": {
            "count": 2,
            "items": [
                {"id": 1, "categories": ["Middag"]},
                {"id": 2, "categories": ["Frukost"]},
            ],
        }
    }
    result = client._apply_must_filter(
        data,
        [{"attributeName": "categories", "values": []}],
    )
    items = result["results"]["items"]
    assert len(items) == 0


def test_apply_should_filter_ranks_by_match_count():
    """Should filter ranks items by how many conditions they match (contextual relevance)."""
    client = make_client()
    data = {
        "results": {
            "count": 4,
            "items": [
                {"id": 1, "categories": ["Middag", "Vegetariskt"]},
                {"id": 2, "categories": ["Middag"]},
                {"id": 3, "categories": ["Vegetariskt"]},
                {"id": 4, "categories": ["Frukost"]},
            ],
        }
    }
    result = client._apply_should_filter(
        data,
        [
            {"attributeName": "categories", "values": ["Middag"]},
            {"attributeName": "categories", "values": ["Vegetariskt"]},
        ],
    )
    items = result["results"]["items"]
    # Recipe 1 matches both (score 2), Recipe 2 matches Middag (score 1),
    # Recipe 3 matches Vegetariskt (score 1), Recipe 4 matches none (score 0)
    # Order: 1 first (highest score), then 2 and 3, then 4 last
    assert len(items) == 4
    assert items[0]["id"] == 1  # matches both should conditions
    assert items[-1]["id"] == 4  # matches none


def test_apply_should_filter_keeps_all_items():
    """Should filter does not filter out items — all items remain, just reordered."""
    client = make_client()
    data = {
        "results": {
            "count": 3,
            "items": [
                {"id": 1, "categories": ["Middag"]},
                {"id": 2, "categories": ["Frukost"]},
                {"id": 3, "categories": ["Efterrätt"]},
            ],
        }
    }
    result = client._apply_should_filter(
        data,
        [{"attributeName": "categories", "values": ["Nötter"]}],
    )
    items = result["results"]["items"]
    assert len(items) == 3  # all items retained, just reordered (all score 0)
