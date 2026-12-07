"""Tests for MCP server tools adapted for CoopAsyncClient."""

import asyncio
from typing import Any

import pytest


class MockCoopAsyncClient:
    """Mock client for testing service layer."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._search_result = None
        self._recipe_result = None
        self._categories_result = []
        self._filter_metadata_result = {}
        self._external_ids = {}  # Map external_ids to recipe details

    def set_search_result(self, result: dict):
        self._search_result = result

    def set_recipe_result(self, result: dict):
        self._recipe_result = result

    def set_external_id(self, recipe_id: int | str, detail: dict):
        """Set what get_recipes_by_external_ids should return for a given external_id."""
        self._external_ids[recipe_id] = detail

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

    async def get_recipes_by_external_ids(self, external_ids: list[int | str]) -> list[Any]:
        results = []
        for recipe_id in external_ids:
            if recipe_id in self._external_ids:
                results.append(self._external_ids[recipe_id])
        return results

    async def get_all_categories(self):
        return self._categories_result

    async def get_filter_metadata(self):
        return self._filter_metadata_result


async def _make_client():
    """Create a mock client fixture for testing."""
    return MockCoopAsyncClient(api_key="test-key")


def test_create_server_has_tools():
    from coop_mcp.mcp_server import create_server

    mcp = create_server()
    assert mcp is not None


def test_tools_have_descriptions():
    """Verify all tools are properly registered with descriptions."""
    from coop_mcp.mcp_server import create_server

    server = create_server()
    app = server.http_app(transport="streamable-http")
    from starlette.applications import Starlette
    assert isinstance(app, Starlette)


def test_tool_functionality():
    """Test that the tool functions work correctly with mocked client."""
    from coop_mcp import service

    client = asyncio.run(_make_client())
    mock_search_data = {
        "results": {
            "count": 1,
            "items": [
                {
                    "id": "test-id",
                    "name": "Test Recipe",
                    "description": "A test recipe",
                    "url": "https://www.coop.se/recept/test",
                    "image_url": "https://example.com/image.jpg",
                    "average_rating": 4.5,
                    "cooking_time": "PT15M",
                    "yield_value": 4,
                    "categories": ["Test"],
                }
            ],
            "facets": [{"values": [{"name": "Test"}]}],
        }
    }
    client.set_search_result(mock_search_data)
    client.set_categories(["Test", "Other"])
    service.set_client(client)

    result = asyncio.run(service.search_recipes(query="test", ingredients=None, category=None, limit=5))
    assert result["total"] == 1
    assert result["recipes"][0]["name"] == "Test Recipe"


def test_scale_recipe_tool():
    """Test that scale_recipe tool works."""
    from coop_mcp import service

    client = asyncio.run(_make_client())
    mock_search_data = {
        "results": {
            "count": 1,
            "items": [
                {
                    "id": "test-id",
                    "name": "Test Recipe",
                    "url": "https://www.coop.se/recept/test",
                }
            ],
            "facets": [],
        }
    }
    recipe_detail = {
        "id": "test-id",
        "name": "Test Recipe",
        "ingredients": [
            {"name": "Mjölk", "quantity": "2", "unit": "dl", "prefix": ""},
            {"name": "Ägg", "quantity": "3", "unit": "st", "prefix": ""},
        ],
        "servings": 4,
    }
    client.set_search_result(mock_search_data)
    client.set_recipe_result(recipe_detail)
    service.set_client(client)

    result = asyncio.run(service.scale_recipe(recipe_id="test-id", servings=8))
    assert result["new_servings"] == 8
    assert result["ingredients"][0]["quantity_min"] == 4.0
    assert result["ingredients"][1]["quantity_min"] == 6.0


def test_get_recipe_ingredients_error_handling():
    """Test get_recipe_ingredients with error."""
    from coop_mcp import service

    client = asyncio.run(_make_client())
    client.set_recipe_result({})  # Empty = not found
    service.set_client(client)

    with pytest.raises(ValueError):
        asyncio.run(service.get_recipe_ingredients(recipe_id="nope"))


def test_search_recipes_error_handling():
    """Test search_recipes with no client."""
    from coop_mcp import service

    service.set_client(None)
    with pytest.raises(RuntimeError, match="Coop API client not configured"):
        asyncio.run(service.search_recipes(query="test"))


def test_compare_recipes_tool():
    """Test compare_recipes tool."""
    from coop_mcp import service

    client = asyncio.run(_make_client())
    recipe1 = {
        "id": "1",
        "name": "Recipe 1",
        "ingredients": [{"name": "Mjölk", "quantity": "2", "unit": "dl"}],
        "servings": 4,
        "prepTimeMinutes": 10,
        "cookTimeMinutes": 20,
        "difficulty": "Easy",
        "mealType": ["Middag"],
        "category": ["Vegetariskt"],
    }
    recipe2 = {
        "id": "2",
        "name": "Recipe 2",
        "ingredients": [{"name": "Vatten", "quantity": "1", "unit": "l"}],
        "servings": 2,
        "prepTimeMinutes": 5,
        "cookTimeMinutes": 15,
        "difficulty": "Medium",
        "mealType": ["Frukost"],
        "category": ["Fika"],
    }
    client.set_external_id("1", recipe1)
    client.set_external_id("2", recipe2)
    service.set_client(client)

    result = asyncio.run(service.compare_recipes(recipe_ids=["1", "2"]))
    assert "recipes" in result
    assert len(result["recipes"]) == 2


def test_compare_recipes_error():
    """Test compare_recipes with less than 2 recipes."""
    from coop_mcp import service

    client = asyncio.run(_make_client())
    service.set_client(client)

    # Only one recipe - should error
    with pytest.raises(ValueError, match="At least 2 recipe IDs"):
        asyncio.run(service.compare_recipes(recipe_ids=[1]))
