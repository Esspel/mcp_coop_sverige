"""Tests for MCP server tools adapted for CoopAsyncClient."""

import asyncio
from typing import Any


class MockCoopAsyncClient:
    """Mock client for testing service layer (matches wrapper interface)."""

    def __init__(self):
        self._search_result = None
        self._recipe_result = None
        self._categories_result = []
        self._filter_metadata_result = {}
        self._external_ids = {}  # Map external_ids to recipe details
        self._loyalty_balance_result = {}
        self._loyalty_summary_result = {}
        self._loyalty_timeline_result = []
        self._shopping_lists_result = []
        self._created_list_result = {}
        self._delete_result = False
        self._added_item_result = {}
        self._updated_item_result = {}
        self._actions_result = {}
        self._offers_result = []
        self._activated_offer_result = {}
        self._deactivated_offer_result = {}
        self._favorite_stores_result = []
        self._stores_by_coords_result = []
        self._store_info_result = {}
        self._sorting_groups_result = []
        self._purchase_history_result = {}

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

    def set_loyalty_balance(self, result: dict):
        self._loyalty_balance_result = result

    def set_loyalty_summary(self, result: dict):
        self._loyalty_summary_result = result

    def set_loyalty_timeline(self, result: list):
        self._loyalty_timeline_result = result

    def set_shopping_lists(self, result: list):
        self._shopping_lists_result = result

    def set_created_list(self, result: dict):
        self._created_list_result = result

    def set_delete_result(self, result: bool):
        self._delete_result = result

    def set_added_item(self, result: dict):
        self._added_item_result = result

    def set_updated_item(self, result: dict):
        self._updated_item_result = result

    def set_actions_result(self, result: dict):
        self._actions_result = result

    def set_offers(self, result: list):
        self._offers_result = result

    def set_activated_offer(self, result: dict):
        self._activated_offer_result = result

    def set_deactivated_offer(self, result: dict):
        self._deactivated_offer_result = result

    def set_favorite_stores(self, result: list):
        self._favorite_stores_result = result

    def set_stores_by_coords(self, result: list):
        self._stores_by_coords_result = result

    def set_store_info(self, result: dict):
        self._store_info_result = result

    def set_sorting_groups(self, result: list):
        self._sorting_groups_result = result

    def set_purchase_history(self, result: dict):
        self._purchase_history_result = result

    async def search_recipes(self, *args, **kwargs):
        if self._search_result is not None:
            return self._search_result
        return {"results": {"count": 0, "items": [], "facets": []}}

    async def get_recipe_by_id(self, recipe_id: int | str):
        if self._recipe_result:
            return self._recipe_result
        if recipe_id in self._external_ids:
            return self._external_ids[recipe_id]
        if str(recipe_id) in self._external_ids:
            return self._external_ids[str(recipe_id)]
        raise ValueError(f"Recipe {recipe_id} not found")

    async def get_all_categories(self):
        # Wrapper calls search_recipes internally
        result = await self.search_recipes(query="")
        raw = getattr(result, "raw", result)
        facets_dict: dict[str, list[dict[str, Any]]] = {}
        if isinstance(raw, dict):
            facets = raw.get("results", {}).get("facets", [])
            for facet in facets:
                name = facet.get("name")
                if name:
                    facets_dict[name] = facet.get("values", [])
        return [c.get("value", "") for c in facets_dict.get("category", []) if c.get("value")]

    async def get_filter_metadata(self):
        # Wrapper calls search_recipes internally
        result = await self.search_recipes(query="")
        raw = getattr(result, "raw", result)
        facets_dict: dict[str, list[dict[str, Any]]] = {}
        if isinstance(raw, dict):
            facets = raw.get("results", {}).get("facets", [])
            for facet in facets:
                name = facet.get("name")
                if name:
                    facets_dict[name] = facet.get("values", [])
        return {
            "categories": [c.get("value", "") for c in facets_dict.get("category", []) if c.get("value")],
            "meal_types": [c.get("value", "") for c in facets_dict.get("meal_type", []) if c.get("value")],
            "difficulties": [c.get("value", "") for c in facets_dict.get("difficulty", []) if c.get("value")],
            "special_diets": [c.get("value", "") for c in facets_dict.get("special_diet", []) if c.get("value")],
            "cooking_time_bins": [c.get("value", "") for c in facets_dict.get("cooking_time_bin", []) if c.get("value")],
        }

    async def get_recipes_by_external_ids(self, external_ids: list[int | str]) -> list[dict[str, Any]]:
        """Return recipe details for the given external IDs."""
        results = []
        for eid in external_ids:
            if eid in self._external_ids:
                results.append(self._external_ids[eid])
            else:
                raise ValueError(f"Recipe {eid} not found")
        return results

    async def get_loyalty_balance(self):
        return self._loyalty_balance_result

    async def get_loyalty_summary_yearly(self):
        return self._loyalty_summary_result

    async def get_loyalty_bonus_levels(self):
        # Wrapper calls model_dump() and returns the dict
        result = self._loyalty_timeline_result
        if hasattr(result, "model_dump"):
            return result.model_dump()
        return result

    async def get_shopping_lists(self):
        # Wrapper returns list of dicts from model_dump
        # But _normalize_shopping_list uses getattr which fails on dict.items method
        # So we wrap each dict in an object with proper attributes
        class MockList:
            def __init__(self, data):
                for k, v in data.items():
                    setattr(self, k, v)

        return [MockList(item) for item in self._shopping_lists_result]

    async def create_shopping_list(self, name):
        # Wrapper expects result with model_dump()
        result = self._created_list_result

        class MockList:
            def __init__(self, data):
                for k, v in data.items():
                    setattr(self, k, v)

            def model_dump(self):
                return result

        return MockList(result)

    async def delete_shopping_list(self, shopping_list_id):
        return {"success": self._delete_result}

    async def add_item_to_shopping_list(self, shopping_list_id, name, quantity=None, unit=None, placement=None):
        return self._added_item_result

    async def update_item_in_shopping_list(self, shopping_list_id, product_id, name=None, quantity=None, unit=None, placement=None, is_checked=None, external_ingredient_id=None):
        return self._updated_item_result

    async def delete_item_from_shopping_list(self, shopping_list_id, product_id):
        return {"success": self._delete_result}

    async def execute_shopping_list_actions(self, actions):
        return self._actions_result

    async def get_personal_offers(self, store_ledger=None):
        self.last_store_ledger = store_ledger
        return self._offers_result

    async def activate_offer(self, identifier):
        # Wrapper expects result with model_dump()
        # Same endpoint toggles, so deactivated_offer_result takes precedence if set
        result = self._deactivated_offer_result or self._activated_offer_result

        class MockOffer:
            def __init__(self, data):
                for k, v in data.items():
                    setattr(self, k, v)

            def model_dump(self):
                return result

        return MockOffer(result)

    async def deactivate_offer(self, identifier):
        # Wrapper calls activate_offer internally (same endpoint toggles)
        # So we need to return a result with model_dump()
        result = self._deactivated_offer_result or self._activated_offer_result

        class MockOffer:
            def __init__(self, data):
                for k, v in data.items():
                    setattr(self, k, v)

            def model_dump(self):
                return result

        return MockOffer(result)

    async def add_offer_to_shopping_list(self, shopping_list_id, offer):
        # Wrapper passes the whole offer object, mock returns the activated offer result
        result = self._activated_offer_result

        class MockOffer:
            def __init__(self, data):
                for k, v in data.items():
                    setattr(self, k, v)

            def model_dump(self):
                return result

        return MockOffer(result)

    async def get_favorite_stores(self):
        return self._favorite_stores_result

    async def get_stores_by_coordinates(self, latitude, longitude, *, limit=None):
        return self._stores_by_coords_result

    async def get_store_info(self, ledger_account_number):
        return self._store_info_result

    async def get_sorting_groups(self, store_ledger_account_number):
        # Wrapper returns list from underlying client
        # Items need model_dump() for normalization
        result = self._sorting_groups_result

        class MockGroup:
            def __init__(self, data):
                for k, v in data.items():
                    setattr(self, k, v)

            def model_dump(self):
                return result[0] if isinstance(result, list) and result else {}

        return [MockGroup(item) for item in result]

    async def get_purchase_history(self, year, month=None):
        return self._purchase_history_result


async def _make_client():
    """Create and return a mock client."""
    return MockCoopAsyncClient()


def test_search_recipes_tool():
    """Test search_recipes tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_search_result({"results": {"count": 2, "items": [{"id": "1", "name": "Pasta"}]}})
    mcp.coop_client = client

    result = asyncio.run(service.search_recipes(query="pasta"))
    assert result["total"] == 2
    assert len(result["recipes"]) == 1
    assert result["recipes"][0]["name"] == "Pasta"


def test_get_recipe_tool():
    """Test get_recipe tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_recipe_result({"id": "123", "name": "Pancakes"})
    mcp.coop_client = client

    result = asyncio.run(service.get_recipe(recipe_id=123))
    assert result["name"] == "Pancakes"


def test_get_recipe_scaled_ingredients_tool():
    """Test get_recipe_scaled_ingredients tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_recipe_result({"id": "1", "name": "Test", "scaled_ingredients": [{"name": "flour", "quantity": 2, "unit": "dl"}]})
    mcp.coop_client = client

    result = asyncio.run(service.get_recipe_scaled_ingredients(recipe_id=1))
    assert len(result["scaled_ingredients"]) == 1
    assert result["scaled_ingredients"][0]["name"] == "flour"


def test_scale_recipe_tool():
    """Test scale_recipe tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_recipe_result({"id": "1", "name": "Test", "servings": 4, "scaled_ingredients": [{"name": "flour", "quantity": 2, "unit": "dl"}]})
    mcp.coop_client = client

    result = asyncio.run(service.scale_recipe(servings=8, recipe_id=1))
    assert result["target_servings"] == 8


def test_compare_recipes_tool():
    """Test compare_recipes tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    recipe1 = {"id": "1", "name": "Recipe 1", "scaled_ingredients": [{"name": "salt", "quantity": 1, "unit": "tsk"}]}
    recipe2 = {"id": "2", "name": "Recipe 2", "scaled_ingredients": [{"name": "sugar", "quantity": 2, "unit": "dl"}]}
    client.set_external_id("1", recipe1)
    client.set_external_id("2", recipe2)
    mcp.coop_client = client

    result = asyncio.run(service.compare_recipes(recipe_ids=["1", "2"]))
    assert len(result["recipes"]) == 2
    assert result["recipes"][0]["name"] == "Recipe 1"
    assert result["recipes"][1]["name"] == "Recipe 2"


def test_wrapper_get_all_categories():
    """Test wrapper get_all_categories method."""
    from coop_mcp.coop_api import CoopAsyncClient

    client = asyncio.run(_make_client())
    # get_all_categories calls search_recipes internally
    client.set_search_result({"results": {"facets": [{"name": "category", "values": [{"value": "Cat1"}, {"value": "Cat2"}]}]}})

    wrapper = CoopAsyncClient("test-key")
    wrapper._client = client

    result = asyncio.run(wrapper.get_all_categories())
    assert "Cat1" in result
    assert "Cat2" in result


def test_wrapper_get_filter_metadata():
    """Test wrapper get_filter_metadata method."""
    from coop_mcp.coop_api import CoopAsyncClient

    client = asyncio.run(_make_client())
    # get_filter_metadata calls search_recipes internally
    client.set_search_result(
        {
            "results": {
                "facets": [
                    {"name": "category", "values": [{"value": "Middag"}, {"value": "Frukost"}]},
                    {"name": "meal_type", "values": [{"value": "Middag"}, {"value": "Lunch"}]},
                    {"name": "difficulty", "values": [{"value": "Lätt"}, {"value": "Medium"}]},
                    {"name": "special_diet", "values": [{"value": "Vegetarisk"}, {"value": "Glutenfri"}]},
                ]
            }
        }
    )

    wrapper = CoopAsyncClient("test-key")
    wrapper._client = client

    result = asyncio.run(wrapper.get_filter_metadata())
    assert "Middag" in result["categories"]
    assert "Lunch" in result["meal_types"]
    assert "Lätt" in result["difficulties"]
    assert "Vegetarisk" in result["special_diets"]


def test_get_recipe_categories_tool():
    """Test get_recipe_categories tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    # get_all_categories calls search_recipes
    client.set_search_result({"results": {"facets": [{"name": "category", "values": [{"value": "Cat1"}, {"value": "Cat2"}]}]}})
    mcp.coop_client = client

    result = asyncio.run(service.get_recipe_categories())
    assert "Cat1" in result["categories"]
    assert "Cat2" in result["categories"]


def test_get_recipe_filters_tool():
    """Test get_recipe_categories tool (uses get_all_categories)."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    # get_all_categories calls search_recipes
    client.set_search_result({"results": {"facets": [{"name": "category", "values": [{"value": "Middag"}, {"value": "Frukost"}]}]}})
    mcp.coop_client = client

    result = asyncio.run(service.get_recipe_categories())
    assert "Middag" in result["categories"]
    assert "Frukost" in result["categories"]


def test_get_loyalty_balance_tool():
    """Test get_loyalty_balance tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_loyalty_balance({"totalPoints": 1000, "availablePoints": 500})
    mcp.coop_client = client

    result = asyncio.run(service.get_loyalty_balance())
    assert result["total_points"] == 1000
    assert result["available_points"] == 500


def test_get_loyalty_summary_tool():
    """Test get_loyalty_summary tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_loyalty_summary({"year": 2024, "totalPointsEarned": 5000, "totalPointsRedeemed": 100, "totalSavingsSEK": 500.0})
    mcp.coop_client = client

    result = asyncio.run(service.get_loyalty_summary())
    assert result["year"] == 2024
    assert result["total_points_earned"] == 5000


def test_get_loyalty_timeline_tool():
    """Test get_loyalty_timeline tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())

    # Wrapper expects result with model_dump() returning dict with levels
    class MockTimeline:
        def model_dump(self):
            return {
                "bonusProgressMonetary": "100 kr",
                "bonusProgressPoints": "1000",
                "levels": [{"id": 1, "label": "Level 1", "current": True, "amountRequired": 100, "amountRemaining": 50, "percentage": 50.0, "monetaryEarnings": 10.0}],
            }

    client.set_loyalty_timeline(MockTimeline())
    mcp.coop_client = client

    result = asyncio.run(service.get_loyalty_bonus_levels())
    assert len(result["levels"]) == 1


def test_get_shopping_lists_tool():
    """Test get_shopping_lists tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    # Wrapper returns list of dicts from model_dump, each with items key
    client.set_shopping_lists([{"id": "1", "name": "List 1", "items": []}])
    mcp.coop_client = client

    result = asyncio.run(service.get_shopping_lists())
    assert len(result["shopping_lists"]) == 1
    assert result["shopping_lists"][0]["name"] == "List 1"


def test_create_shopping_list_tool():
    """Test create_shopping_list tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    # Wrapper returns dict with items
    client.set_created_list({"id": "new", "name": "New List", "items": []})
    mcp.coop_client = client

    result = asyncio.run(service.create_shopping_list(name="New List"))
    assert result["name"] == "New List"
    assert "items" in result


def test_delete_shopping_list_tool():
    """Test delete_shopping_list tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_delete_result(True)
    mcp.coop_client = client

    result = asyncio.run(service.delete_shopping_list(shopping_list_id="1"))
    assert result["success"] is True


def test_add_shopping_list_item_tool():
    """Test add_shopping_list_item tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_added_item({"id": "item1", "name": "Apples", "quantity": 2, "unit": "st", "sortingGroup": None, "isChecked": False, "recipeId": None, "productId": None})
    mcp.coop_client = client

    result = asyncio.run(service.add_shopping_list_item(shopping_list_id="1", name="Apples"))
    assert result["success"] is True and result["item"]["name"] == "Apples"


def test_update_shopping_list_item_quantity_tool():
    """Test update_shopping_list_item tool for quantity."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_updated_item({"id": "item1", "name": "Apples", "quantity": 5, "unit": "st", "sortingGroup": None, "isChecked": False, "recipeId": None, "productId": None})
    mcp.coop_client = client

    result = asyncio.run(service.update_shopping_list_item(shopping_list_id="1", product_id="item1", quantity=5))
    assert result["success"] is True and result["item"]["quantity"] == 5


def test_update_shopping_list_item_checked_tool():
    """Test update_shopping_list_item tool for checked."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_updated_item({"id": "item1", "name": "Apples", "quantity": 2, "unit": "st", "sortingGroup": None, "isChecked": True, "recipeId": None, "productId": None})
    mcp.coop_client = client

    result = asyncio.run(service.update_shopping_list_item(shopping_list_id="1", product_id="item1", is_checked=True))
    assert result["success"] is True and result["item"]["is_checked"] is True


def test_delete_shopping_list_item_tool():
    """Test delete_shopping_list_item tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_delete_result(True)
    mcp.coop_client = client

    result = asyncio.run(service.delete_shopping_list_item(shopping_list_id="1", product_id="item1"))
    assert result["success"] is True


def test_execute_shopping_list_actions_tool():
    """Test execute_shopping_list_actions tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_actions_result({"success": True, "result": [{"success": True}]})
    mcp.coop_client = client

    result = asyncio.run(service.execute_shopping_list_actions(actions=[{"action": "add", "item_name": "Milk"}]))
    assert result["success"] is True


def test_add_offer_to_shopping_list_tool():
    """Test add_offer_to_shopping_list tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    # add_offer_to_shopping_list passes offer to underlying client
    client.set_activated_offer({"id": "offer1", "name": "Offer 1", "quantity": 1, "unit": "st", "sortingGroup": None, "isChecked": False, "recipeId": None, "productId": "offer1"})
    mcp.coop_client = client

    result = asyncio.run(service.add_offer_to_shopping_list(shopping_list_id="1", offer={"id": "offer1"}))
    assert result["success"] is True


def test_get_personal_offers_tool():
    """Test get_personal_offers tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_offers(
        [
            {
                "id": "1",
                "identifier": "off1",
                "name": "Offer 1",
                "description": "Desc",
                "category": "Cat",
                "storeId": "s1",
                "validFrom": "2024-01-01",
                "validTo": "2024-12-31",
                "discountPercent": 10,
                "discountType": "percent",
            }
        ]
    )
    mcp.coop_client = client

    result = asyncio.run(service.get_personal_offers())
    assert len(result["offers"]) == 1
    assert result["offers"][0]["name"] == "Offer 1"


def test_activate_personal_offer_tool():
    """Test activate_personal_offer tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_activated_offer(
        {
            "id": "1",
            "identifier": "off1",
            "name": "Offer 1",
            "description": "Desc",
            "category": "Cat",
            "storeId": "s1",
            "validFrom": "2024-01-01",
            "validTo": "2024-12-31",
            "discountPercent": 10,
            "discountType": "percent",
        }
    )
    mcp.coop_client = client

    result = asyncio.run(service.activate_personal_offer(identifier="1"))
    assert result["success"] is True
    assert result["offer"]["name"] == "Offer 1"


def test_deactivate_offer_removed():
    """Coop has no deactivate endpoint (same toggle as activate) - tool must not exist."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    assert not hasattr(service, "deactivate_offer")
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert "deactivate_offer" not in names
    assert "activate_offer" in names


def test_get_favorite_stores_tool():
    """Test get_favorite_stores tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_favorite_stores([{"id": "1", "name": "Store 1", "address": "Addr", "city": "City", "distanceKm": 1.0}])
    mcp.coop_client = client

    result = asyncio.run(service.get_favorite_stores())
    assert len(result["stores"]) == 1
    assert result["stores"][0]["name"] == "Store 1"


def test_get_stores_by_coordinates_tool():
    """Test get_stores_by_coordinates tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_stores_by_coords([{"id": "1", "name": "Store 1", "address": "Addr", "city": "City", "distanceKm": 1.0}])
    mcp.coop_client = client

    result = asyncio.run(service.get_stores_by_coordinates(latitude=59.3, longitude=18.1))
    assert len(result["stores"]) == 1
    assert result["stores"][0]["name"] == "Store 1"


def test_get_store_info_tool():
    """Test get_store_info tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_store_info({"id": "1", "name": "Store 1", "address": "Addr", "city": "City", "postalCode": "12345", "country": "SE", "latitude": 59.3, "longitude": 18.1, "services": []})
    mcp.coop_client = client

    result = asyncio.run(service.get_store_info(ledger_account_number="123456"))
    assert result["name"] == "Store 1"


def test_get_sorting_groups_tool():
    """Test get_sorting_groups tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    # _normalize_sorting_group expects snake_case keys
    client.set_sorting_groups([{"id": "1", "name": "Group 1", "parent_id": None, "sort_order": 1}])
    mcp.coop_client = client

    result = asyncio.run(service.get_sorting_groups(store_ledger_account_number="123456"))
    assert len(result["sorting_groups"]) == 1
    assert result["sorting_groups"][0]["name"] == "Group 1"


def test_get_purchase_history_tool():
    """Test get_purchase_history tool."""
    from coop_mcp import service
    from coop_mcp.mcp_server import mcp

    client = asyncio.run(_make_client())
    client.set_purchase_history({"purchases": [{"date": "2024-01-01", "storeId": "1", "storeName": "Store 1", "totalAmount": 100.0, "items": []}]})
    mcp.coop_client = client

    result = asyncio.run(service.get_purchase_history(year=2024, month=1))
    assert len(result["purchases"]) == 1
