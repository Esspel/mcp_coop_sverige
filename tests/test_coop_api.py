"""Tests adapted for CoopAsyncClient wrapper."""

import asyncio

import pytest

from coop_mcp.coop_api import CoopAsyncClient, CoopAPIError


def make_client():
    return CoopAsyncClient("test-key")


def test_missing_key():
    """Empty subscription key raises CoopAPIError."""
    with pytest.raises(CoopAPIError):
        asyncio.run(CoopAsyncClient("")._ensure_client())


def test_coop_api_error_wrapping():
    """CoopAPIError wraps underlying errors."""
    with pytest.raises(CoopAPIError):
        raise CoopAPIError("test error")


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
    """Should filter ranks items by how many conditions they match (contextual relevance).

    Should uses OR semantics: at least one Should condition must match.
    Items matching none are excluded from results.
    """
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
    # Recipe 3 matches Vegetariskt (score 1), Recipe 4 matches none (score 0) - EXCLUDED
    # Order: 1 first (highest score), then 2 and 3
    assert len(items) == 3  # Item 4 excluded
    assert items[0]["id"] == 1  # matches both should conditions
    assert {item["id"] for item in items} == {1, 2, 3}


def test_apply_should_filter_keeps_all_items():
    """Should filter should exclude items matching none of the should conditions."""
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
    assert len(items) == 0  # All items excluded - none match "Nötter"


def test_apply_ingredients_filter_or_semantics():
    """Ingredients filter uses OR semantics: at least one ingredient must match.

    Uses the batch detail API to fetch ingredient data since the search API
    does not return ingredient information.
    """
    import asyncio
    client = make_client()
    # Mock the detail API responses for each recipe ID
    async def mock_get_recipes_by_external_ids(external_ids):
        results = []
        for rid in external_ids:
            if rid == 1:
                results.append({
                    "id": rid,
                    "name": "Kycklinggryta med bacon",
                    "recipePart": [{
                        "ingredients": [
                            {"name": "kyckling"},
                            {"name": "bacon"},
                        ]
                    }]
                })
            elif rid == 2:
                results.append({
                    "id": rid,
                    "name": "Kycklinggryta",
                    "recipePart": [{
                        "ingredients": [
                            {"name": "kyckling"},
                        ]
                    }]
                })
            elif rid == 3:
                results.append({
                    "id": rid,
                    "name": "Bacon till gryta",
                    "recipePart": [{
                        "ingredients": [
                            {"name": "bacon"},
                        ]
                    }]
                })
            elif rid == 4:
                results.append({
                    "id": rid,
                    "name": "Tofu-stir fry",
                    "recipePart": [{
                        "ingredients": [
                            {"name": "tofu"},
                        ]
                    }]
                })
        return results

    client.get_recipes_by_external_ids = mock_get_recipes_by_external_ids

    # Search results with IDs but no ingredients (as real API returns)
    data = {
        "results": {
            "count": 4,
            "items": [
                {"id": 1},
                {"id": 2},
                {"id": 3},
                {"id": 4},
            ],
        }
    }
    result = asyncio.run(client._apply_ingredients_filter(data, ["kyckling", "bacon"]))
    items = result["results"]["items"]
    # Items 1, 2, 3 match at least one ingredient; item 4 matches none
    assert len(items) == 3
    assert {item["id"] for item in items} == {1, 2, 3}


def test_apply_ingredients_filter_case_insensitive():
    """Ingredients filter is case insensitive.

    Uses the batch detail API to fetch ingredient data since the search API
    does not return ingredient information.
    """
    import asyncio
    client = make_client()
    # Mock the detail API responses for each recipe ID
    async def mock_get_recipes_by_external_ids(external_ids):
        results = []
        for rid in external_ids:
            if rid == 1:
                results.append({
                    "id": rid,
                    "name": "Kycklinggryta med Bacon",
                    "recipePart": [{
                        "ingredients": [
                            {"name": "Kyckling"},
                            {"name": "Bacon"},
                        ]
                    }]
                })
            elif rid == 2:
                results.append({
                    "id": rid,
                    "name": "Tofu-stir fry",
                    "recipePart": [{
                        "ingredients": [
                            {"name": "TOFU"},
                        ]
                    }]
                })
        return results

    client.get_recipes_by_external_ids = mock_get_recipes_by_external_ids

    # Search results with IDs but no ingredients (as real API returns)
    data = {
        "results": {
            "count": 2,
            "items": [
                {"id": 1},
                {"id": 2},
            ],
        }
    }
    result = asyncio.run(client._apply_ingredients_filter(data, ["kyckling", "bacon"]))
    items = result["results"]["items"]
    # Item 1 matches both Kyckling and Bacon; item 2 matches neither
    assert len(items) == 1
    assert items[0]["id"] == 1
