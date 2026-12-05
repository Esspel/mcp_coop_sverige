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