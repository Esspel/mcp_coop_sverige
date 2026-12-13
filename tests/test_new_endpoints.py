"""Tests for the extended coop-api endpoints (HEAD 3046280): wrapper delegation,
service shaping, and tool registration."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from coop_api.exceptions import CoopAPIError

from coop_mcp import service
from coop_mcp.coop_api import CoopAsyncClient, _to_dict_or
from coop_mcp.mcp_server import mcp

NEW_TOOLS = [
    "get_household",
    "add_household_member",
    "get_associations",
    "get_eligible_for_points",
    "get_points_matrix",
    "get_expiring_points",
    "get_monthly_earnings",
    "get_previous_summary",
    "get_timeline_summary",
    "get_consumption",
    "get_consumption_peer",
    "get_health_summary",
    "get_voucher_details",
    "purchase_offer",
    "get_point_transactions",
    "get_point_withdrawals",
    "get_bonus_transactions",
    "get_connected_cards",
    "add_connected_card",
    "delete_connected_card",
    "get_stores_by_ids",
    "add_favorite_store",
    "remove_favorite_store",
    "get_store_sub_pages",
    "get_store_campaign_page",
    "get_profile",
    "create_default_profile",
    "update_profile",
    "get_favorite_products",
    "add_favorite_product",
    "remove_favorite_product",
    "get_current_user",
    "get_smart_shopping_lists",
    "get_smart_shopping_list",
    "get_suggested_list",
    "save_suggested_list",
    "search_ingredients",
    "get_grouped_recommendations",
    "rename_smart_shopping_list",
    "add_recipe_to_smart_list",
    "remove_recipe_from_smart_list",
    "search_products",
    "search_stores_query",
    "search_entities",
    "search_entities_by_attribute",
    "search_entities_by_id",
    "search_pointshop_by_id",
    "search_pointshop",
    "autocomplete",
    "get_related_products",
    "get_related_products_multiple",
    "get_product_promotions",
    "get_popular_recommendations",
    "get_basket_recommendations",
    "get_complementary_recommendations",
    "get_recent_recommendations",
    "get_recent_recipe_recommendations",
    "get_article_sustainability",
    "get_recipe_rating",
    "get_my_recipe_rating",
    "rate_recipe",
    "get_recipe_comments",
    "save_recipe_comment",
    "get_favorite_recipes",
    "save_favorite_recipe",
    "remove_favorite_recipe",
    "get_recipe_category_list",
    "get_recipe_categories_by_id",
    "get_product_substitutes",
    "search_recipes_by_ean",
]


def test_all_new_tools_registered():
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert set(NEW_TOOLS) <= names
    # Renames must not clobber the pre-existing facet-based tool.
    assert "get_recipe_categories" in names


def test_to_dict_or_passthrough():
    assert _to_dict_or({"a": 1}) == {"a": 1}
    assert _to_dict_or("raw") == {}
    assert _to_dict_or(None) == {}


def _wire(client, upstream):
    client._client = upstream
    return client


@pytest.mark.asyncio
async def test_wrapper_dedelegates_extended_loyalty():
    model = MagicMock(spec=["to_dict"])
    model.to_dict.return_value = {"amount": 42}
    upstream = MagicMock()
    upstream.get_expiring_points = AsyncMock(return_value=[model])
    household = MagicMock(spec=["to_dict"])
    household.to_dict.return_value = {"members": []}
    upstream.get_household = AsyncMock(return_value=household)
    client = _wire(CoopAsyncClient(), upstream)
    assert await client.get_expiring_points(2026) == [{"amount": 42}]
    assert await client.get_household() == {"members": []}


@pytest.mark.asyncio
async def test_wrapper_renames_loop_searches():
    upstream = MagicMock()
    upstream.search_products_loop = AsyncMock(return_value=MagicMock(model_dump=lambda: {"items": []}))
    upstream.search_stores_loop = AsyncMock(return_value=MagicMock(model_dump=lambda: {"items": []}))
    client = _wire(CoopAsyncClient(), upstream)
    await client.search_products("mjölk", store_id="253000")
    upstream.search_products_loop.assert_awaited_once()
    await client.search_stores_query("coop")
    upstream.search_stores_loop.assert_awaited_once()


@pytest.mark.asyncio
async def test_wrapper_ledger_validation():
    client = CoopAsyncClient()
    with pytest.raises(CoopAPIError):
        await client.add_favorite_store("12345")
    with pytest.raises(CoopAPIError):
        await client.get_store_sub_pages("abcdef")


class _SvcClient:
    async def get_expiring_points(self, year):
        return [{"amount": 10}, {"amount": 5}]

    async def get_eligible_for_points(self):
        return True

    async def get_household(self):
        return {"members": [{"name": "A"}]}


def test_service_extended_shapes():
    mcp.coop_client = _SvcClient()
    assert asyncio.run(service.get_expiring_points(2026)) == {"expiring_points": [{"amount": 10}, {"amount": 5}]}
    assert asyncio.run(service.get_eligible_for_points()) == {"eligible_for_points": True}
    assert asyncio.run(service.get_household()) == {"members": [{"name": "A"}]}
