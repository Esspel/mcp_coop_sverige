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
    client = make_client()
    # Mock the detail API responses for each recipe ID
    def mock_get_recipes_by_external_ids(external_ids):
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
    result = client._apply_ingredients_filter(data, ["kyckling", "bacon"])
    items = result["results"]["items"]
    # Items 1, 2, 3 match at least one ingredient; item 4 matches none
    assert len(items) == 3
    assert {item["id"] for item in items} == {1, 2, 3}


def test_apply_ingredients_filter_case_insensitive():
    """Ingredients filter is case insensitive.

    Uses the batch detail API to fetch ingredient data since the search API
    does not return ingredient information.
    """
    client = make_client()
    # Mock the detail API responses for each recipe ID
    def mock_get_recipes_by_external_ids(external_ids):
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
    result = client._apply_ingredients_filter(data, ["kyckling", "bacon"])
    items = result["results"]["items"]
    assert len(items) == 1
    assert items[0]["id"] == 1


def test_category_meal_type_combined_or_semantics():
    """Category and meal_type both use 'categories' attribute; should be combined with OR."""
    client = make_client()
    data = {
        "results": {
            "count": 4,
            "items": [
                {"id": 1, "categories": ["Middag", "Kyckling"]},
                {"id": 2, "categories": ["Middag"]},
                {"id": 3, "categories": ["Frukost", "Kyckling"]},
                {"id": 4, "categories": ["Frukost"]},
            ],
        }
    }
    # Simulate the grouped filter: both "Middag" and "Kyckling" under "categories"
    # Using must filter since API applies AND between different filter objects
    # but we want OR within the same attribute
    result = client._apply_must_filter(
        data,
        [{"attributeName": "categories", "values": ["Middag", "Kyckling"]}],
    )
    items = result["results"]["items"]
    # All items that have either "Middag" or "Kyckling" should match
    # Item 1: has both -> match
    # Item 2: has Middag -> match
    # Item 3: has Kyckling -> match
    # Item 4: has neither -> excluded
    assert len(items) == 3
    assert {item["id"] for item in items} == {1, 2, 3}


def test_regression_chicken_bacon_middag():
    """Regression test for chicken + bacon + Middag returning irrelevant results like Saffransmums.

    Before fix: search with ingredients=["kyckling", "bacon"] and category="Middag"
    would return recipes like Saffransmums because API's AND between category and ingredients
    combined with OR within ingredients gave wrong results.
    After fix: ingredients filter is applied locally with OR, category is applied via API
    with correct grouping.
    """
    client = make_client()

    # Mock the detail API responses for each recipe ID
    def mock_get_recipes_by_external_ids(external_ids):
        results = []
        for rid in external_ids:
            if rid == 1:
                results.append({
                    "id": rid,
                    "name": "Kyckling med bacon",
                    "categories": ["Middag"],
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
                    "categories": ["Middag"],
                    "recipePart": [{
                        "ingredients": [
                            {"name": "kyckling"},
                            {"name": "morötter"},
                        ]
                    }]
                })
            elif rid == 3:
                results.append({
                    "id": rid,
                    "name": "Baconpasta",
                    "categories": ["Middag"],
                    "recipePart": [{
                        "ingredients": [
                            {"name": "bacon"},
                            {"name": "pasta"},
                        ]
                    }]
                })
            elif rid == 4:
                results.append({
                    "id": rid,
                    "name": "Saffransmums",
                    "categories": ["Fika"],
                    "recipePart": [{
                        "ingredients": [
                            {"name": "saffran"},
                            {"name": "smör"},
                        ]
                    }]
                })
            elif rid == 5:
                results.append({
                    "id": rid,
                    "name": "Tofu wok",
                    "categories": ["Middag"],
                    "recipePart": [{
                        "ingredients": [
                            {"name": "tofu"},
                            {"name": "broccoli"},
                        ]
                    }]
                })
        return results

    client.get_recipes_by_external_ids = mock_get_recipes_by_external_ids

    data = {
        "results": {
            "count": 5,
            "items": [
                {"id": 1, "name": "Kyckling med bacon", "categories": ["Middag"]},
                {"id": 2, "name": "Kycklinggryta", "categories": ["Middag"]},
                {"id": 3, "name": "Baconpasta", "categories": ["Middag"]},
                {"id": 4, "name": "Saffransmums", "categories": ["Fika"]},
                {"id": 5, "name": "Tofu wok", "categories": ["Middag"]},
            ],
        }
    }
    # Apply category filter via API simulation (Middag)
    result = client._apply_must_filter(
        data,
        [{"attributeName": "categories", "values": ["Middag"]}],
    )
    # Then apply ingredients filter locally with OR (kyckling OR bacon)
    result = client._apply_ingredients_filter(result, ["kyckling", "bacon"])
    items = result["results"]["items"]
    # Should get items 1, 2, 3 (Middag + at least one of kyckling/bacon)
    # Item 4 (Saffransmums) excluded: not Middag
    # Item 5 excluded: Middag but no kyckling or bacon
    assert len(items) == 3
    assert {item["id"] for item in items} == {1, 2, 3}
    assert not any(item["name"] == "Saffransmums" for item in items)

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
    client = make_client()
    # Mock the detail API responses for each recipe ID
    def mock_get_recipes_by_external_ids(external_ids):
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
    result = client._apply_ingredients_filter(data, ["kyckling", "bacon"])
    items = result["results"]["items"]
    # Items 1, 2, 3 match at least one ingredient; item 4 matches none
    assert len(items) == 3
    assert {item["id"] for item in items} == {1, 2, 3}


def test_apply_ingredients_filter_case_insensitive():
    """Ingredients filter is case insensitive.

    Uses the batch detail API to fetch ingredient data since the search API
    does not return ingredient information.
    """
    client = make_client()
    # Mock the detail API responses for each recipe ID
    def mock_get_recipes_by_external_ids(external_ids):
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
    result = client._apply_ingredients_filter(data, ["kyckling", "bacon"])
    items = result["results"]["items"]
    assert len(items) == 1
    assert items[0]["id"] == 1


def test_category_meal_type_combined_or_semantics():
    """Category and meal_type both use 'categories' attribute; should be combined with OR."""
    client = make_client()
    data = {
        "results": {
            "count": 4,
            "items": [
                {"id": 1, "categories": ["Middag", "Kyckling"]},
                {"id": 2, "categories": ["Middag"]},
                {"id": 3, "categories": ["Frukost", "Kyckling"]},
                {"id": 4, "categories": ["Frukost"]},
            ],
        }
    }
    # Simulate the grouped filter: both "Middag" and "Kyckling" under "categories"
    # Using must filter since API applies AND between different filter objects
    # but we want OR within the same attribute
    result = client._apply_must_filter(
        data,
        [{"attributeName": "categories", "values": ["Middag", "Kyckling"]}],
    )
    items = result["results"]["items"]
    # All items that have either "Middag" or "Kyckling" should match
    # Item 1: has both -> match
    # Item 2: has Middag -> match
    # Item 3: has Kyckling -> match
    # Item 4: has neither -> excluded
    assert len(items) == 3
    assert {item["id"] for item in items} == {1, 2, 3}


def test_regression_chicken_bacon_middag():
    """Regression test for chicken + bacon + Middag returning irrelevant results like Saffransmums.

    Before fix: search with ingredients=["kyckling", "bacon"] and category="Middag"
    would return recipes like Saffransmums because API's AND between category and ingredients
    combined with OR within ingredients gave wrong results.
    After fix: ingredients filter is applied locally with OR, category is applied via API
    with correct grouping.
    """
    client = make_client()

    # Mock the detail API responses for each recipe ID
    def mock_get_recipes_by_external_ids(external_ids):
        results = []
        for rid in external_ids:
            if rid == 1:
                results.append({
                    "id": rid,
                    "name": "Kyckling med bacon",
                    "categories": ["Middag"],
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
                    "categories": ["Middag"],
                    "recipePart": [{
                        "ingredients": [
                            {"name": "kyckling"},
                            {"name": "morötter"},
                        ]
                    }]
                })
            elif rid == 3:
                results.append({
                    "id": rid,
                    "name": "Baconpasta",
                    "categories": ["Middag"],
                    "recipePart": [{
                        "ingredients": [
                            {"name": "bacon"},
                            {"name": "pasta"},
                        ]
                    }]
                })
            elif rid == 4:
                results.append({
                    "id": rid,
                    "name": "Saffransmums",
                    "categories": ["Fika"],
                    "recipePart": [{
                        "ingredients": [
                            {"name": "saffran"},
                            {"name": "smör"},
                        ]
                    }]
                })
            elif rid == 5:
                results.append({
                    "id": rid,
                    "name": "Tofu wok",
                    "categories": ["Middag"],
                    "recipePart": [{
                        "ingredients": [
                            {"name": "tofu"},
                            {"name": "broccoli"},
                        ]
                    }]
                })
        return results

    client.get_recipes_by_external_ids = mock_get_recipes_by_external_ids

    data = {
        "results": {
            "count": 5,
            "items": [
                {"id": 1, "name": "Kyckling med bacon", "categories": ["Middag"]},
                {"id": 2, "name": "Kycklinggryta", "categories": ["Middag"]},
                {"id": 3, "name": "Baconpasta", "categories": ["Middag"]},
                {"id": 4, "name": "Saffransmums", "categories": ["Fika"]},
                {"id": 5, "name": "Tofu wok", "categories": ["Middag"]},
            ],
        }
    }
    # Apply category filter via API simulation (Middag)
    result = client._apply_must_filter(
        data,
        [{"attributeName": "categories", "values": ["Middag"]}],
    )
    # Then apply ingredients filter locally with OR (kyckling OR bacon)
    result = client._apply_ingredients_filter(result, ["kyckling", "bacon"])
    items = result["results"]["items"]
    # Should get items 1, 2, 3 (Middag + at least one of kyckling/bacon)
    # Item 4 (Saffransmums) excluded: not Middag
    # Item 5 excluded: Middag but no kyckling or bacon
    assert len(items) == 3
    assert {item["id"] for item in items} == {1, 2, 3}
    assert not any(item["name"] == "Saffransmums" for item in items)

