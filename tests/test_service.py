import pytest

from coop_mcp import service
from coop_mcp.coop_api import CoopAPIClient, CoopAPIError
from coop_mcp.ingredient_parser import ParsedIngredient


def test_set_client_and_search():
    client = CoopAPIClient("key")
    service.set_client(client)
    data = {"results": {"count": 1, "items": [{"id": "1", "name": "A", "url": "https://external.api.coop.se/x"}], "facets": [{"values": [{"name": "Cat"}]}]}}
    client.search = lambda *a, **k: data
    client.categories = lambda: ["Cat"]
    result = service.search_recipes(None, None, None)
    assert result["total"] == 1
    assert result["returned"] == 1
    assert result["items"][0]["id"] == "1"
    assert result["categories"] == ["Cat"]


def test_get_recipe_by_id_missing():
    service.set_client(CoopAPIClient("key"))
    # Mock search to return empty results
    client = service.get_client()
    client.search = lambda *a, **k: {"results": {"count": 0, "items": [], "facets": []}}
    with pytest.raises(ValueError):
        service.get_recipe(recipe_id="nope")


def test_scale_recipe_invalid_servings():
    service.set_client(CoopAPIClient("key"))
    with pytest.raises(ValueError):
        service.scale_recipe(recipe_id="x", servings=0)


def test_get_recipe_ingredients_structured():
    """Test get_recipe_ingredients with structured ingredients from API."""
    service.set_client(CoopAPIClient("key"))
    client = service.get_client()

    # Mock detail API response with structured ingredients
    def mock_get_recipe_by_id(recipe_id):
        return {
            "id": recipe_id,
            "name": "Test Recipe",
            "preamble": "Description",
            "url": f"https://coop.se/recept/test/",
            "imageUrl": "https://img.coop.se/test.jpg",
            "avgRating": 4.5,
            "numberOfServings": 4,
            "categories": ["Middag"],
            "cookingInstructions": "<p>Steg 1</p><p>Steg 2</p>",
            "recipePart": [{
                "name": "Huvud",
                "ingredients": [
                    {"name": "smör", "quantity": 100, "unit": "g", "prefix": "ca"},
                    {"name": "mjöl", "quantity": 2, "unit": "dl"},
                    {"name": "salt", "quantity": "1/2", "unit": "tsk"},
                    {"name": "smör till stekning", "quantity": None, "unit": ""},
                ]
            }]
        }

    client.get_recipe_by_id = mock_get_recipe_by_id

    result = service.get_recipe_ingredients(recipe_id=5062095, target_servings=6)

    assert result["recipe_name"] == "Test Recipe"
    assert result["original_servings"] == 4
    assert result["target_servings"] == 6
    assert result["scaled"] is True
    assert len(result["ingredients"]) == 4

    # Check first ingredient (with quantity, unit, prefix)
    ing0 = result["ingredients"][0]
    assert ing0["name"] == "smör"
    assert ing0["quantity_min"] == 100.0
    assert ing0["unit"] == "g"
    assert ing0["prefix"] == "ca"
    assert ing0["scaled_quantity_min"] == 150.0  # 100 * 1.5

    # Check second ingredient
    ing1 = result["ingredients"][1]
    assert ing1["name"] == "mjöl"
    assert ing1["quantity_min"] == 2.0
    assert ing1["unit"] == "dl"
    assert ing1["scaled_quantity_min"] == 3.0  # 2 * 1.5

    # Check third ingredient (fraction)
    ing2 = result["ingredients"][2]
    assert ing2["name"] == "salt"
    assert ing2["quantity_min"] == 0.5
    assert ing2["unit"] == "tsk"
    assert ing2["scaled_quantity_min"] == 0.75  # 0.5 * 1.5

    # Check fourth ingredient (no quantity - non-scalable)
    ing3 = result["ingredients"][3]
    assert ing3["name"] == "smör till stekning"
    assert ing3["quantity_min"] is None
    assert ing3["scalable"] is False
    assert "scaled_quantity_min" not in ing3 or ing3.get("scaled_quantity_min") is None


def test_get_recipe_ingredients_yield_value_fallback():
    """Test get_recipe_ingredients uses yield_value when servings missing."""
    service.set_client(CoopAPIClient("key"))
    client = service.get_client()

    def mock_get_recipe_by_id(recipe_id):
        return {
            "id": recipe_id,
            "name": "Test Recipe",
            "numberOfServings": None,  # Missing!
            "yieldValue": 6,  # Should use this as fallback
            "recipePart": [{
                "ingredients": [
                    {"name": "smör", "quantity": 200, "unit": "g"},
                ]
            }]
        }

    client.get_recipe_by_id = mock_get_recipe_by_id

    result = service.get_recipe_ingredients(recipe_id=5062095)

    assert result["original_servings"] == 6  # Uses yieldValue as fallback


def test_scale_recipe_with_structured_ingredients():
    """Test scale_recipe with structured ingredients from API."""
    service.set_client(CoopAPIClient("key"))
    client = service.get_client()

    def mock_get_recipe_by_id(recipe_id):
        return {
            "id": recipe_id,
            "name": "Scale Test Recipe",
            "numberOfServings": 4,
            "recipePart": [{
                "ingredients": [
                    {"name": "havredryck", "quantity": 6, "unit": "dl"},
                    {"name": "havregryn", "quantity": "3 1/2", "unit": "dl"},
                    {"name": "socker", "quantity": "1-2", "unit": "dl"},
                    {"name": "smör till stekning", "quantity": None, "unit": ""},
                ]
            }],
            "cookingInstructions": "<p>Steg 1</p><p>Steg 2</p>",
        }

    client.get_recipe_by_id = mock_get_recipe_by_id

    result = service.scale_recipe(recipe_id=5062095, servings=6)

    assert result["recipe_name"] == "Scale Test Recipe"
    assert result["original_servings"] == 4
    assert result["target_servings"] == 6
    assert len(result["scaled_ingredients"]) == 4

    # Check havredryck: 6 * 1.5 = 9
    ing0 = result["scaled_ingredients"][0]
    assert ing0["name"] == "havredryck"
    assert ing0["scaled_quantity_min"] == 9.0

    # Check havregryn: 3.5 * 1.5 = 5.25
    ing1 = result["scaled_ingredients"][1]
    assert ing1["name"] == "havregryn"
    assert ing1["scaled_quantity_min"] == 5.25

    # Check socker range: 1-2 -> 1.5-3
    ing2 = result["scaled_ingredients"][2]
    assert ing2["name"] == "socker"
    assert ing2["scaled_quantity_min"] == 1.5
    assert ing2["scaled_quantity_max"] == 3.0

    # Check non-scalable preserved
    ing3 = result["scaled_ingredients"][3]
    assert ing3["name"] == "smör till stekning"
    assert ing3["scalable"] is False

    # Instructions should NOT be modified
    assert result["instructions"] == ["Steg 1", "Steg 2"]


def test_scale_recipe_invalid_recipe_id():
    """Test scale_recipe gives understandable error for invalid recipe ID."""
    service.set_client(CoopAPIClient("key"))
    client = service.get_client()

    def mock_get_recipe_by_id(recipe_id):
        raise Exception("404 Not Found")

    client.get_recipe_by_id = mock_get_recipe_by_id

    with pytest.raises(Exception) as exc_info:
        service.scale_recipe(recipe_id=99999999, servings=6)

    assert "404" in str(exc_info.value) or "Not Found" in str(exc_info.value)


def test_compare_recipes_returns_servings_and_cooking_time():
    """Test compare_recipes returns correct servings and cooking time from normalized data."""
    service.set_client(CoopAPIClient("key"))
    client = service.get_client()

    def mock_get_recipe_by_id(recipe_id):
        return {
            "id": recipe_id,
            "name": f"Recipe {recipe_id}",
            "numberOfServings": 4,
            "cookingTime": 45,
            "preparationTime": 15,
            "totalTime": 60,
            "avgRating": 4.5,
            "recipePart": [{
                "ingredients": [
                    {"name": "smör", "quantity": 100, "unit": "g"},
                    {"name": "mjöl", "quantity": 2, "unit": "dl"},
                ]
            }],
            "cookingInstructions": "<p>Steg 1</p>",
            "proteinGram": 20.0,
            "carbGram": 30.0,
            "fatGram": 15.0,
        }

    client.get_recipe_by_id = mock_get_recipe_by_id

    result = service.compare_recipes(urls=[], external_ids=[1001, 1002])

    assert result["total"] == 2
    assert len(result["recipes"]) == 2
    assert result["recipes"][0]["servings"] == 4
    assert result["recipes"][0]["cook_time"] == 45
    assert result["recipes"][0]["prep_time"] == 15
    assert result["recipes"][1]["servings"] == 4
    assert result["recipes"][1]["cook_time"] == 45

    # Check comparison summary
    assert "comparison" in result
    assert "common" in result["comparison"]
    assert "differences" in result["comparison"]
    # All recipes have same servings and cook_time -> should be in common
    assert result["comparison"]["common"].get("portions") == 4
    assert result["comparison"]["common"].get("tillagningstid") == 45


def test_compare_recipes_highlights_differences():
    """Test compare_recipes highlights differences between recipes."""
    service.set_client(CoopAPIClient("key"))
    client = service.get_client()

    def mock_get_recipe_by_id(recipe_id):
        if recipe_id == 1001:
            return {
                "id": 1001,
                "name": "Recipe A",
                "numberOfServings": 4,
                "cookingTime": 30,
                "avgRating": 4.0,
                "recipePart": [{"ingredients": [{"name": "smör", "quantity": 100, "unit": "g"}]}],
            }
        else:
            return {
                "id": 1002,
                "name": "Recipe B",
                "numberOfServings": 6,
                "cookingTime": 60,
                "avgRating": 5.0,
                "recipePart": [{"ingredients": [{"name": "smör", "quantity": 100, "unit": "g"}]}],
            }

    client.get_recipe_by_id = mock_get_recipe_by_id

    result = service.compare_recipes(urls=[], external_ids=[1001, 1002])

    assert result["total"] == 2
    # Differences should show servings and cook_time differ
    assert "portions" in result["comparison"]["differences"]
    assert "tillagningstid" in result["comparison"]["differences"]
    assert result["comparison"]["differences"]["portions"]["Recipe A"] == 4
    assert result["comparison"]["differences"]["portions"]["Recipe B"] == 6


def test_search_recipes_with_all_filters():
    """Test search_recipes accepts all filter parameters."""
    service.set_client(CoopAPIClient("key"))
    client = service.get_client()

    # Mock search to return empty results
    client.search = lambda *a, **k: {"results": {"count": 0, "items": []}, "_meta": {}}
    client.categories = lambda: ["Cat"]

    result = service.search_recipes(
        query="kyckling",
        ingredients=["kyckling", "grädde"],
        category="Middag",
        meal_type="Middag",
        difficulty="Enkel",
        max_time_minutes=30,
        min_rating=4.0,
        special_diet=["Vegetariskt"],
        limit=5,
        sort_by="rating",
    )

    assert result["total"] == 0
    assert result["returned"] == 0


def test_zero_quantity_treated_as_non_scalable():
    """Test that zero quantity ingredients are treated as non-scalable."""
    from coop_mcp.ingredient_parser import parse_ingredient

    # Test structured ingredient with zero quantity
    obj = {"name": "smör", "quantity": "0.0", "unit": "", "prefix": ""}
    result = parse_ingredient(obj)
    assert result.quantity_min is None
    assert result.scalable is False

    # Test integer zero
    obj2 = {"name": "smör", "quantity": 0, "unit": ""}
    result2 = parse_ingredient(obj2)
    assert result2.quantity_min is None
    assert result2.scalable is False