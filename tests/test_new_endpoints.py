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
    "add_recipe_to_shopping_list",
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


class _RecipeSvcClient:
    def __init__(self, *, apply=True):
        self.added = None
        # Real API returns list[dict] with "id"/"name"/"items"; items carry
        # recipe_id/recipeId. (Object-attribute fakes masked the dict bug.)
        self.lists = [{"id": "3134989", "name": "Test list", "items": []}]
        self.apply = apply

    async def get_shopping_lists(self):
        return self.lists

    async def add_recipe_to_shopping_list(self, list_id, recipe_id, ingredients=None):
        self.added = (list_id, recipe_id, ingredients)
        if self.apply:
            lst = next(item for item in self.lists if str(item["id"]) == str(list_id))
            lst["items"].append({"id": str(len(lst["items"]) + 1), "name": "pasta", "recipe_id": str(recipe_id)})
        return {
            "result": {},
            "recipe_id": str(recipe_id),
            "internal_recipe_id": "12833",
            "ingredient_count": 1,
        }


def test_service_add_recipe_to_shopping_list_verifies():
    original = getattr(mcp, "coop_client", None)
    client = _RecipeSvcClient()
    mcp.coop_client = client
    try:
        result = asyncio.run(service.add_recipe_to_shopping_list("3134989", 4628368))
    finally:
        mcp.coop_client = original
    assert result["success"] is True
    assert result["verified"] is True
    assert result["ingredient_count"] == 1
    assert client.added == ("3134989", 4628368, None)


def test_service_add_recipe_to_shopping_list_accepts_keyword_list_id():
    """Regression: the MCP tool passes shopping_list_id= as a keyword; the service
    parameter must be named shopping_list_id (not list_id) or this raises TypeError."""
    original = getattr(mcp, "coop_client", None)
    mcp.coop_client = _RecipeSvcClient()
    try:
        result = asyncio.run(service.add_recipe_to_shopping_list(shopping_list_id="3134989", recipe_id=4628368))
    finally:
        mcp.coop_client = original
    assert result["success"] is True
    assert result["verified"] is True


def test_service_add_recipe_to_shopping_list_verifies_dict_shape_by_recipe_id():
    """Regression: real API returns list[dict] with recipe_id on items. The old
    code read lst.id/.raw/.items object attrs and threw a generic AttributeError
    after a successful add (surfacing as 'An unexpected error occurred...').
    Here the item count is UNCHANGED, so only recipe_id detection can confirm."""

    class _DictClient:
        def __init__(self):
            self.added = None
            # 1 item with a DIFFERENT recipe id; count == 1 before and after.
            self.lists = [{"id": "999", "name": "New Year", "items": [{"id": "1", "name": "old", "recipe_id": "0000001"}]}]

        async def get_shopping_lists(self):
            return self.lists

        async def add_recipe_to_shopping_list(self, list_id, recipe_id, ingredients=None):
            self.added = (list_id, recipe_id, ingredients)
            lst = next(item for item in self.lists if str(item["id"]) == str(list_id))
            # Replace the single item so count stays 1 but recipe_id becomes target.
            lst["items"] = [{"id": "1", "name": "formbröd", "recipe_id": str(recipe_id)}]
            return {"recipe_id": str(recipe_id), "internal_recipe_id": "999999"}

    original = getattr(mcp, "coop_client", None)
    mcp.coop_client = _DictClient()
    try:
        result = asyncio.run(service.add_recipe_to_shopping_list("999", 702264))
    finally:
        mcp.coop_client = original
    assert result["success"] is True
    assert result["verified"] is True


class _ScalingClient:
    """Fake client: returns a recipe detail and captures the ingredient rows
    passed to add_recipe_to_shopping_list (dict-shaped shopping list, real API)."""

    def __init__(self, detail):
        self.detail = detail
        self.added_ingredients = "UNCHANGED"
        self.lists = [{"id": "999", "name": "Test", "items": []}]

    async def get_recipe_by_id(self, recipe_id):
        return self.detail

    async def get_shopping_lists(self):
        return self.lists

    async def add_recipe_to_shopping_list(self, list_id, recipe_id, ingredients=None):
        self.added_ingredients = ingredients
        self.lists[0]["items"].append({"id": "1", "name": "x", "recipe_id": str(recipe_id)})
        return {"recipe_id": str(recipe_id), "internal_recipe_id": "0"}


_SCALE_DETAIL = {
    "ingredients": ["160 g fish", "6 st bread", "salt", "4 st eggs"],
    "numberOfServings": 4,
}


def test_add_recipe_to_shopping_list_scales_servings():
    from coop_mcp.ingredient_parser import format_quantity

    original = getattr(mcp, "coop_client", None)
    fake = _ScalingClient(_SCALE_DETAIL)
    mcp.coop_client = fake
    try:
        result = asyncio.run(service.add_recipe_to_shopping_list("999", 12345, servings=3))
    finally:
        mcp.coop_client = original

    assert result["success"] is True
    assert result["verified"] is True
    assert result["scaled"] is True
    assert result["servings"] == 3

    rows = fake.added_ingredients
    assert isinstance(rows, list) and len(rows) == 4
    by_name = {r["name"]: r for r in rows}
    # Scalable items scaled 4 -> 3 (factor 0.75)
    assert by_name["fish"]["quantity"] == format_quantity(160 * 0.75)
    assert by_name["fish"]["unit"] == "g"
    assert by_name["bread"]["quantity"] == format_quantity(6 * 0.75)
    assert by_name["eggs"]["quantity"] == format_quantity(4 * 0.75)
    # Non-scalable staple (no numeric quantity) keeps a name-only row, not dropped
    assert "quantity" not in by_name["salt"]


def test_add_recipe_to_shopping_list_servings_none_uses_original_expansion():
    original = getattr(mcp, "coop_client", None)
    fake = _ScalingClient(_SCALE_DETAIL)
    mcp.coop_client = fake
    try:
        result = asyncio.run(service.add_recipe_to_shopping_list("999", 12345))
    finally:
        mcp.coop_client = original
    # No servings -> ingredients=None -> API expands original recipe (no scaling)
    assert fake.added_ingredients is None
    assert result["scaled"] is False
    assert result["servings"] is None


def test_add_recipe_to_shopping_list_explicit_ingredients_take_precedence():
    original = getattr(mcp, "coop_client", None)
    fake = _ScalingClient(_SCALE_DETAIL)
    mcp.coop_client = fake
    explicit = [{"name": "fish", "quantity": "50", "unit": "g"}]
    try:
        result = asyncio.run(service.add_recipe_to_shopping_list("999", 12345, ingredients=explicit, servings=3))
    finally:
        mcp.coop_client = original
    # Explicit ingredients win over servings; no scaling applied
    assert fake.added_ingredients == explicit
    assert result["scaled"] is False


def test_service_add_recipe_to_shopping_list_rejects_empty_rows():
    original = getattr(mcp, "coop_client", None)
    mcp.coop_client = _RecipeSvcClient()
    try:
        with pytest.raises(CoopAPIError, match="non-empty"):
            asyncio.run(service.add_recipe_to_shopping_list("3134989", 4628368, []))
    finally:
        mcp.coop_client = original


def test_service_add_recipe_to_shopping_list_raises_when_unverified():
    original = getattr(mcp, "coop_client", None)
    mcp.coop_client = _RecipeSvcClient(apply=False)
    try:
        with pytest.raises(CoopAPIError, match="not verified"):
            asyncio.run(service.add_recipe_to_shopping_list("3134989", 4628368))
    finally:
        mcp.coop_client = original
