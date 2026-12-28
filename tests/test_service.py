"""Tests for service layer adapted for CoopAsyncClient."""

import asyncio

import pytest

from fastmcp import FastMCP

from coop_mcp import service
from coop_mcp.mcp_server import mcp


class MockCoopAsyncClient:
    """Mock client for testing service layer."""

    def __init__(self):
        self._search_result = None
        self._recipe_result = None
        self._categories_result = []
        self._filter_metadata_result = {}

    def set_search_result(self, result: dict):
        self._search_result = result

    def set_recipe_result(self, result: dict):
        self._recipe_result = result

    def set_categories(self, cats: list[str]):
        self._categories_result = cats

    def set_filter_metadata(self, meta: dict):
        self._filter_metadata_result = meta

    async def search_recipes(self, *args, **kwargs):
        if self._search_result is not None:
            return self._search_result
        return {"results": {"count": 0, "items": [], "facets": []}}

    async def get_recipe_by_id(self, recipe_id: int | str):
        if self._recipe_result:
            return self._recipe_result
        raise ValueError(f"Recipe {recipe_id} not found")

    async def get_all_categories(self):
        return self._categories_result

    async def get_filter_metadata(self):
        return self._filter_metadata_result


async def _make_client():
    """Create a mock client fixture for testing."""
    return MockCoopAsyncClient()


def test_set_client_and_search():
    client = asyncio.run(_make_client())
    client.set_search_result(
        {"results": {"count": 1, "items": [{"id": "1", "name": "A", "url": "https://external.api.coop.se/x"}], "facets": [{"values": [{"name": "Cat"}]}]}}
    )
    mcp.coop_client = client
    result = asyncio.run(service.search_recipes(None, None, None))
    assert result["total"] == 1
    assert len(result["recipes"]) == 1
    assert result["recipes"][0]["recipe_id"] == "1"


def test_get_recipe_by_id_missing():
    client = asyncio.run(_make_client())
    client.set_search_result({"results": {"count": 0, "items": [], "facets": []}})
    mcp.coop_client = client
    with pytest.raises(ValueError):
        asyncio.run(service.get_recipe(recipe_id="nope"))


def test_scale_recipe_invalid_servings():
    client = asyncio.run(_make_client())
    mcp.coop_client = client
    with pytest.raises(ValueError):
        asyncio.run(service.scale_recipe(recipe_id="x", servings=0))


def test_get_recipe_scaled_ingredients_structured():
    client = asyncio.run(_make_client())
    recipe_data = {
        "id": "123",
        "name": "Test Recipe",
        "scaled_ingredients": [
            {"name": "Mjölk", "quantity": "2", "unit": "dl", "prefix": ""},
            {"name": "Ägg", "quantity": "3", "unit": "st", "prefix": ""},
        ],
    }
    client.set_recipe_result(recipe_data)
    from coop_mcp.mcp_server import mcp
    mcp.coop_client = client
    result = asyncio.run(service.get_recipe_scaled_ingredients(recipe_id="123"))
    assert len(result["scaled_ingredients"]) == 2
    assert result["scaled_ingredients"][0]["name"] == "Mjölk"
    assert result["scaled_ingredients"][1]["name"] == "Ägg"


def test_get_recipe_scaled_ingredients_fallback_search():
    """get_recipe_scaled_ingredients raises ValueError when recipe not found."""
    client = asyncio.run(_make_client())
    client.set_recipe_result({})  # Empty = not found
    from coop_mcp.mcp_server import mcp
    mcp.coop_client = client
    with pytest.raises(ValueError):
        asyncio.run(service.get_recipe_scaled_ingredients(recipe_id="999"))


def test_scale_recipe_structured():
    client = asyncio.run(_make_client())
    recipe_data = {
        "id": "1",
        "name": "Scaled Recipe",
        "ingredients": [
            {"name": "Mjölk", "quantity": "2", "unit": "dl", "prefix": ""},
            {"name": "Ägg", "quantity": "2", "unit": "st", "prefix": ""},
        ],
        "servings": 4,
    }
    client.set_recipe_result(recipe_data)
    from coop_mcp.mcp_server import mcp
    mcp.coop_client = client
    result = asyncio.run(service.scale_recipe(recipe_id="1", servings=8))
    # Mjölk: 2 * 8/4 = 4 dl
    # Ägg: 2 * 8/4 = 4 st
    assert result["target_servings"] == 8
    assert result["scaled_ingredients"][0]["quantity_min"] == 4.0
    assert result["scaled_ingredients"][1]["quantity_min"] == 4.0


def test_get_recipe():
    client = asyncio.run(_make_client())
    recipe_data = {
        "id": "1",
        "name": "Pancakes",
        "description": "Fluffy pancakes",
        "scaled_ingredients": [{"name": "Mjölk", "quantity": "2", "unit": "dl", "prefix": ""}],
        "instructions": "Mix and fry",
        "servings": 4,
        "prepTimeMinutes": 10,
        "cookTimeMinutes": 10,
        "difficulty": "Easy",
        "mealType": ["Frukost"],
        "category": ["Fika"],
        "imageUrl": "https://example.com/pancakes.jpg",
    }
    client.set_recipe_result(recipe_data)
    from coop_mcp.mcp_server import mcp
    mcp.coop_client = client
    result = asyncio.run(service.get_recipe(recipe_id="1"))
    assert result["recipe_id"] == "1"
    assert result["name"] == "Pancakes"
    assert "scaled_ingredients" in result


def test_search_recipes_no_client():
    """search_recipes should raise RuntimeError if no client set."""
    from coop_mcp.mcp_server import mcp
    mcp.coop_client = None
    with pytest.raises(RuntimeError, match="No Coop client bound to current request"):
        asyncio.run(service.search_recipes(None, None, None))


def test_get_recipe_no_client():
    """get_recipe should raise RuntimeError if no client set."""
    from coop_mcp.mcp_server import mcp
    mcp.coop_client = None
    with pytest.raises(RuntimeError, match="No Coop client bound to current request"):
        asyncio.run(service.get_recipe(recipe_id="1"))


# Ingredient parser tests (unchanged from original)
def test_parse_ingredient_quantity_string():
    from coop_mcp.ingredient_parser import parse_ingredient

    obj = {"name": "smör", "quantity": "1.5", "unit": "g", "prefix": ""}
    result = parse_ingredient(obj)
    assert result.name == "smör"
    assert result.quantity_min == 1.5
    assert result.quantity_max is None
    assert result.unit == "g"
    assert result.scalable is True


def test_parse_ingredient_range():
    from coop_mcp.ingredient_parser import parse_ingredient

    obj = {"name": "smör", "quantity": "1-2", "unit": "g", "prefix": ""}
    result = parse_ingredient(obj)
    assert result.name == "smör"
    assert result.quantity_min == 1.0
    assert result.quantity_max == 2.0
    assert result.scalable is True


def test_parse_ingredient_zero_quantity():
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


def test_parse_ingredient_missing_quantity():
    from coop_mcp.ingredient_parser import parse_ingredient

    obj = {"name": "smör", "unit": "g", "prefix": ""}
    result = parse_ingredient(obj)
    assert result.quantity_min is None
    assert result.scalable is False


def test_parse_ingredient_non_numeric():
    from coop_mcp.ingredient_parser import parse_ingredient

    obj = {"name": "smör", "quantity": "en klick", "unit": "", "prefix": ""}
    result = parse_ingredient(obj)
    assert result.quantity_min is None
    assert result.scalable is False


def test_parse_ingredient_empty_string():
    from coop_mcp.ingredient_parser import parse_ingredient

    obj = {"name": "smör", "quantity": "", "unit": "g", "prefix": ""}
    result = parse_ingredient(obj)
    assert result.quantity_min is None
    assert result.scalable is False


def test_parse_ingredient_with_prefix():
    from coop_mcp.ingredient_parser import parse_ingredient

    obj = {"name": "smör", "quantity": "1", "unit": "g", "prefix": "ca "}
    result = parse_ingredient(obj)
    assert result.name == "smör"
    assert result.quantity_min == 1.0
    assert result.unit == "g"
    assert result.prefix == "ca "


def test_parse_ingredient_unknown_type():
    from coop_mcp.ingredient_parser import parse_ingredient

    # Input is already a dict, so this covers the else branch
    obj = {"name": "smör", "quantity": "1", "unit": "g", "prefix": ""}
    result = parse_ingredient(obj)
    assert result.name == "smör"
    assert result.quantity_min == 1.0
    assert result.unit == "g"
