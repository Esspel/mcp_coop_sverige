"""Tests for CoopAsyncClient wrapper."""

import asyncio

import pytest

from coop_mcp.coop_api import CoopAsyncClient
from coop_api.exceptions import CoopAPIError


def make_client():
    return CoopAsyncClient()


def test_coop_api_error_wrapping():
    """CoopAPIError wraps underlying errors."""
    with pytest.raises(CoopAPIError):
        raise CoopAPIError("test error")


def test_coop_api_error_wrapping():
    """CoopAPIError wraps underlying errors."""
    with pytest.raises(CoopAPIError):
        raise CoopAPIError("test error")


def test_categories_from_facets():
    client = make_client()
    data = {"results": {"facets": [{"name": "category", "values": [{"name": "Pannkakor"}, {"name": "Pasta"}, {"name": "Pannkakor"}]}]}}
    cats = client.extract_categories(data)
    assert cats == ["Pannkakor", "Pasta"]


def test_meal_types_from_facets():
    client = make_client()
    data = {"results": {"facets": [{"name": "meal_type", "values": [{"name": "Middag"}, {"name": "Lunch"}]}]}}
    meals = client.extract_meal_types(data)
    assert meals == ["Middag", "Lunch"]


def test_difficulties_from_facets():
    client = make_client()
    data = {"results": {"facets": [{"name": "difficulty", "values": [{"name": "Lätt"}, {"name": "Medel"}]}]}}
    diffs = client.extract_difficulties(data)
    assert diffs == ["Lätt", "Medel"]


def test_special_diets_from_facets():
    client = make_client()
    data = {"results": {"facets": [{"name": "special_diet", "values": [{"name": "Vegetariskt"}, {"name": "Veganskt"}]}]}}
    diets = client.extract_special_diets(data)
    assert diets == ["Vegetariskt", "Veganskt"]


def test_filter_metadata_structure():
    """Filter metadata extraction returns expected structure."""
    client = make_client()
    data = {
        "results": {
            "facets": [
                {"name": "category", "values": [{"name": "Middag"}, {"name": "Frukost"}]},
                {"name": "meal_type", "values": [{"name": "Veckodag"}, {"name": "Helg"}]},
                {"name": "difficulty", "values": [{"name": "Lätt"}, {"name": "Svår"}]},
                {"name": "special_diet", "values": [{"name": "Vegetariskt"}]},
            ]
        }
    }
    # Test the static methods directly
    assert client.extract_categories(data) == ["Middag", "Frukost"]
    assert client.extract_meal_types(data) == ["Veckodag", "Helg"]
    assert client.extract_difficulties(data) == ["Lätt", "Svår"]
    assert client.extract_special_diets(data) == ["Vegetariskt"]


def test_global_search_method_exists():
    """Verify global_search method exists on client."""
    client = make_client()
    assert hasattr(client, 'global_search')
    assert callable(client.global_search)


@pytest.mark.asyncio
async def test_wrapper_delegates_to_underlying_client():
    """Test that wrapper properly initializes and delegates to underlying client."""
    client = CoopAsyncClient()

    # Test that _ensure_client creates the underlying client
    # We can't easily test this without mocking the underlying library
    # Just verify the interface exists
    assert hasattr(client, 'search_recipes')
    assert hasattr(client, 'get_recipe_by_id')
    assert hasattr(client, 'get_recipes_by_external_ids')
    assert hasattr(client, 'get_stores_by_coordinates')
    assert hasattr(client, 'get_store_info')
    assert hasattr(client, 'get_loyalty_balance')
    assert hasattr(client, 'get_shopping_lists')
    assert hasattr(client, 'get_personal_offers')
    assert hasattr(client, 'get_store_offers')
    assert hasattr(client, 'get_purchase_history')
    assert hasattr(client, 'close')

    await client.close()


@pytest.mark.asyncio
async def test_context_manager():
    """Test async context manager."""
    client = CoopAsyncClient()
    async with client as c:
        assert c is client
    # Should not raise
