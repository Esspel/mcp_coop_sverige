"""Wrapper around coop-api library's CoopAsyncClient."""

from __future__ import annotations

from typing import Any

from coop_api import CoopAsyncClient as CoopAsyncClientBase
from coop_api.config import (
    API_BASE,
    API_V1,
    API_V2,
    API_V3,
    API_V4,
    DEFAULT_SUB_KEY,
    OFFERS_BASE,
    PERSONAL_OFFERS_BASE,
    RECEIPT_SUB_KEY,
    RECIPE_DETAIL_BASE,
    RECIPE_SEARCH_URL,
    SHOPPING_LIST_BASE,
    STORE_BASE,
    STORE_SUB_KEY,
)


class CoopAPIError(Exception):
    """Custom exception for Coop API errors."""
    pass


class CoopAsyncClient:
    """Wrapper providing the interface expected by the MCP service layer."""

    def __init__(self, api_key: str, session=None, session_cookie: str = "") -> None:
        """Initialize the wrapper.

        Args:
            api_key: Coop subscription key
            session: Optional aiohttp session (will create one if not provided)
            session_cookie: Session cookie for authentication
        """
        if not api_key:
            raise CoopAPIError("Empty API key")
        self._api_key = api_key
        self._session = session
        self._session_cookie = session_cookie
        self._client: CoopAsyncClientBase | None = None

    async def _ensure_client(self) -> CoopAsyncClientBase:
        """Lazy-initialize the underlying CoopAsyncClient."""
        if self._client is None:
            import aiohttp
            if self._session is None:
                self._session = aiohttp.ClientSession()
            self._client = CoopAsyncClientBase(
                session=self._session,
                session_cookie=self._session_cookie,
                subscription_key=self._api_key,
            )
        return self._client

    async def close(self) -> None:
        """Close the underlying session."""
        if self._client:
            await self._client.close()
        if self._session:
            await self._session.close()

    # Recipe search
    async def search_recipes(
        self,
        query: str = "",
        limit: int = 20,
        ingredients: list[str] | None = None,
        category: str | None = None,
        meal_type: list[str] | None = None,
        difficulty: str | None = None,
        max_time_minutes: int | None = None,
        min_rating: float | None = None,
        special_diet: list[str] | None = None,
        must: list[dict[str, Any]] | None = None,
        should: list[dict[str, Any]] | None = None,
        must_not: list[dict[str, Any]] | None = None,
        sort_by: str | None = None,
    ) -> dict[str, Any]:
        """Search recipes."""
        client = await self._ensure_client()
        result = await client.search_recipes(
            query=query,
            ingredients=ingredients,
            category=category,
            meal_type=meal_type,
            difficulty=difficulty,
            max_time_minutes=max_time_minutes,
            min_rating=min_rating,
            special_diet=special_diet,
            limit=limit,
            sort_by=sort_by,
        )
        # Apply local filters for AND/OR/NOT semantics
        if must:
            result = self._apply_must_filter(result, must)
        if should:
            result = self._apply_should_filter(result, should)
        if must_not:
            result = self._apply_must_not_filter(result, must_not)
        if ingredients:
            result = await self._apply_ingredients_filter(result, ingredients)
        return result

    # Recipe detail
    async def get_recipe_by_id(self, recipe_id: int | str) -> Any:
        """Get recipe by ID."""
        client = await self._ensure_client()
        return await client.get_recipe_by_id(recipe_id)

    async def get_recipes_by_external_ids(self, external_ids: list[int | str]) -> list[Any]:
        """Get multiple recipes by external IDs."""
        client = await self._ensure_client()
        return await client.get_recipes_by_external_ids(external_ids)

    # Category and filter metadata
    async def get_all_categories(self) -> list[str]:
        """Get all categories."""
        client = await self._ensure_client()
        result = await client.search_recipes(query="", limit=1)
        categories = result.get("facets", {}).get("category", [])
        return [c.get("value") for c in categories if c.get("value")]

    async def get_filter_metadata(self) -> dict[str, Any]:
        """Get filter metadata (categories, meal types, difficulties, special diets)."""
        client = await self._ensure_client()
        result = await client.search_recipes(query="", limit=1)
        facets = result.get("facets", {})
        return {
            "categories": [c.get("value") for c in facets.get("category", []) if c.get("value")],
            "meal_types": [c.get("value") for c in facets.get("meal_type", []) if c.get("value")],
            "difficulties": [c.get("value") for c in facets.get("difficulty", []) if c.get("value")],
            "special_diets": [c.get("value") for c in facets.get("special_diet", []) if c.get("value")],
        }

    # ------------------------------------------------------------------
    # Static helpers for filter metadata extraction
    # ------------------------------------------------------------------

    @staticmethod
    def extract_categories(data: dict[str, Any]) -> list[str]:
        """Extract unique category names from search response facets.

        Expects data["results"]["facets"] to be a list of dicts, each with a
        "values" key containing a list of dicts with a "name" key.
        """
        categories: list[str] = []
        seen: set[str] = set()
        results = data.get("results", {})
        facets = results.get("facets", [])
        for facet in facets:
            for value in facet.get("values", []):
                name = value.get("name")
                if name and name not in seen:
                    seen.add(name)
                    categories.append(name)
        return categories

    # ------------------------------------------------------------------
    # Local filter helpers (AND/OR/NOT semantics) — kept for compatibility
    # with service layer
    # ------------------------------------------------------------------

    def _apply_must_filter(
        self,
        data: dict[str, Any],
        must: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Apply must (AND) filtering locally — all conditions must match.

        Each condition is a dict with 'attributeName' and 'values' keys.
        An item must match ALL conditions to be kept.
        """
        items = data.get("results", {}).get("items", [])
        filtered_items = []
        for item in items:
            if self._item_matches_all_conditions(item, must):
                filtered_items.append(item)
        data["results"] = data.get("results", {})
        data["results"]["items"] = filtered_items
        data["results"]["count"] = len(filtered_items)
        return data

    def _item_matches_all_conditions(
        self, item: dict[str, Any], conditions: list[dict[str, Any]]
    ) -> bool:
        """Check if item matches all must conditions."""
        for condition in conditions:
            attr = condition.get("attributeName")
            values = condition.get("values", [])
            if not attr or not values:
                continue
            item_values = item.get(attr, [])
            if isinstance(item_values, str):
                item_values = [item_values]
            if not any(v in item_values for v in values):
                return False
        return True

    def _apply_should_filter(
        self,
        data: dict[str, Any],
        should: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Apply should (OR) filtering locally — items ranked by how many conditions match.

        At least one should condition must match for item to be included.
        Items matching more conditions rank higher.
        """
        items = data.get("results", {}).get("items", [])
        scored_items = []
        for item in items:
            score = self._count_matching_conditions(item, should)
            if score > 0:
                scored_items.append((score, item))
        # Sort by score descending
        scored_items.sort(key=lambda x: x[0], reverse=True)
        filtered_items = [item for _, item in scored_items]
        data["results"] = data.get("results", {})
        data["results"]["items"] = filtered_items
        data["results"]["count"] = len(filtered_items)
        return data

    def _count_matching_conditions(
        self, item: dict[str, Any], conditions: list[dict[str, Any]]
    ) -> int:
        """Count how many should conditions an item matches."""
        count = 0
        for condition in conditions:
            attr = condition.get("attributeName")
            values = condition.get("values", [])
            if not attr or not values:
                continue
            item_values = item.get(attr, [])
            if isinstance(item_values, str):
                item_values = [item_values]
            if any(v in item_values for v in values):
                count += 1
        return count

    def _apply_must_not_filter(
        self,
        data: dict[str, Any],
        must_not: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Apply must_not (NOT) filtering locally — items matching any condition are excluded."""
        items = data.get("results", {}).get("items", [])
        filtered_items = []
        for item in items:
            if not self._item_matches_any_condition(item, must_not):
                filtered_items.append(item)
        data["results"] = data.get("results", {})
        data["results"]["items"] = filtered_items
        data["results"]["count"] = len(filtered_items)
        return data

    def _item_matches_any_condition(
        self, item: dict[str, Any], conditions: list[dict[str, Any]]
    ) -> bool:
        """Check if item matches any must_not condition."""
        for condition in conditions:
            attr = condition.get("attributeName")
            values = condition.get("values", [])
            if not attr or not values:
                continue
            item_values = item.get(attr, [])
            if isinstance(item_values, str):
                item_values = [item_values]
            if any(v in item_values for v in values):
                return True
        return False

    async def _get_recipe_ingredients_batch(
        self,
        recipe_ids: list[int | str],
    ) -> dict[int | str, list[str]]:
        """Fetch ingredient names for multiple recipes in a single batch call."""
        if not recipe_ids:
            return {}
        details = await self.get_recipes_by_external_ids(recipe_ids)
        ingredient_map: dict[int | str, list[str]] = {}
        for detail in details:
            # Handle both dict and object formats
            if isinstance(detail, dict):
                recipe_id = detail.get("recipe_id") or detail.get("id")
                ingredients = detail.get("ingredients")
                if ingredients is None:
                    recipe_part = detail.get("recipePart")
                    if isinstance(recipe_part, list) and recipe_part:
                        ingredients = recipe_part[0].get("ingredients")
            else:
                recipe_id = getattr(detail, "recipe_id", None) or getattr(detail, "id", None)
                ingredients = getattr(detail, "ingredients", None)
            if ingredients and recipe_id is not None:
                ingredient_names = [
                    ing.get("name", "").lower()
                    for ing in ingredients
                    if isinstance(ing, dict) and ing.get("name")
                ]
                ingredient_map[recipe_id] = ingredient_names
        return ingredient_map

    async def _apply_ingredients_filter(
        self,
        data: dict[str, Any],
        ingredients: list[str],
    ) -> dict[str, Any]:
        """Apply ingredients filter — items must contain at least one of the ingredients.

        Uses the batch detail API to fetch ingredient data since the search API
        does not return ingredient information.
        """
        if not ingredients:
            return data
        items = data.get("results", {}).get("items", [])
        if not items:
            return data
        recipe_ids = [item.get("id") for item in items if item.get("id")]
        ingredient_map = await self._get_recipe_ingredients_batch(recipe_ids)
        ingredient_set = {ing.lower() for ing in ingredients}
        filtered_items = []
        for item in items:
            rid = item.get("id")
            if rid is not None and rid in ingredient_map:
                item_ingredients = ingredient_map[rid]
                if any(ing in item_ingredients for ing in ingredient_set):
                    filtered_items.append(item)
            elif rid is not None:
                # No ingredient data available — be permissive
                filtered_items.append(item)
            else:
                filtered_items.append(item)
        data["results"] = data.get("results", {})
        data["results"]["items"] = filtered_items
        data["results"]["count"] = len(filtered_items)
        return data

    # Loyalty
    async def get_loyalty_balance(self) -> Any:
        """Get loyalty balance."""
        client = await self._ensure_client()
        return await client.get_loyalty_balance()

    async def get_loyalty_summary_yearly(self) -> Any:
        """Get yearly loyalty summary."""
        client = await self._ensure_client()
        return await client.get_loyalty_summary_yearly()

    async def get_loyalty_timeline(self) -> Any:
        """Get loyalty timeline."""
        client = await self._ensure_client()
        return await client.get_loyalty_timeline()

    # Shopping Lists
    async def get_shopping_lists(self) -> list[Any]:
        """Get all shopping lists."""
        client = await self._ensure_client()
        return await client.get_shopping_lists()

    async def create_shopping_list(self, name: str) -> Any:
        """Create a new shopping list."""
        client = await self._ensure_client()
        return await client.create_shopping_list(name=name)

    async def delete_shopping_list(self, shopping_list_id: str | int) -> Any:
        """Delete a shopping list."""
        client = await self._ensure_client()
        return await client.delete_shopping_list(shopping_list_id=shopping_list_id)

    async def add_item_to_shopping_list(
        self,
        shopping_list_id: str | int,
        name: str,
        quantity: float | None = None,
        unit: str | None = None,
        sorting_group: str | None = None,
        is_checked: bool = False,
        recipe_id: int | None = None,
        product_id: int | None = None,
    ) -> Any:
        """Add item to shopping list."""
        client = await self._ensure_client()
        return await client.add_item_to_shopping_list(
            shopping_list_id=shopping_list_id,
            name=name,
            quantity=quantity,
            unit=unit,
            sorting_group=sorting_group,
            is_checked=is_checked,
            recipe_id=recipe_id,
            product_id=product_id,
        )

    async def update_item_in_shopping_list(
        self,
        shopping_list_id: str | int,
        item_id: str | int,
        name: str | None = None,
        quantity: float | None = None,
        unit: str | None = None,
        sorting_group: str | None = None,
        is_checked: bool | None = None,
    ) -> Any:
        """Update item in shopping list."""
        client = await self._ensure_client()
        return await client.update_item_in_shopping_list(
            shopping_list_id=shopping_list_id,
            item_id=item_id,
            name=name,
            quantity=quantity,
            unit=unit,
            sorting_group=sorting_group,
            is_checked=is_checked,
        )

    async def delete_item_from_shopping_list(
        self,
        shopping_list_id: str | int,
        item_id: str | int,
    ) -> Any:
        """Delete item from shopping list."""
        client = await self._ensure_client()
        return await client.delete_item_from_shopping_list(
            shopping_list_id=shopping_list_id,
            item_id=item_id,
        )

    async def execute_shopping_list_actions(
        self,
        shopping_list_id: str | int,
        actions: list[dict[str, Any]],
    ) -> Any:
        """Execute multiple actions on a shopping list."""
        client = await self._ensure_client()
        return await client.execute_shopping_list_actions(
            shopping_list_id=shopping_list_id,
            actions=actions,
        )

    # Personal Offers
    async def get_personal_offers(self) -> list[Any]:
        """Get personal offers."""
        client = await self._ensure_client()
        return await client.get_personal_offers()

    async def activate_offer(self, offer_identifier: str) -> Any:
        """Activate an offer."""
        client = await self._ensure_client()
        return await client.activate_offer(offer_identifier=offer_identifier)

    async def add_offer_to_shopping_list(
        self,
        shopping_list_id: str | int,
        offer_identifier: str,
    ) -> Any:
        """Add offer to shopping list."""
        client = await self._ensure_client()
        return await client.add_offer_to_shopping_list(
            shopping_list_id=shopping_list_id,
            offer_identifier=offer_identifier,
        )

    # Stores
    async def get_favorite_stores(self) -> list[Any]:
        """Get favorite stores."""
        client = await self._ensure_client()
        return await client.get_favorite_stores()

    async def get_stores_by_coordinates(
        self,
        latitude: float,
        longitude: float,
        radius_km: float = 50,
        limit: int = 20,
    ) -> list[Any]:
        """Get stores by coordinates."""
        client = await self._ensure_client()
        return await client.get_stores_by_coordinates(
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            limit=limit,
        )

    async def get_store_info(self, ledger_account_number: str | int) -> Any:
        """Get store info by ledger account number."""
        client = await self._ensure_client()
        return await client.get_store_info(ledger_account_number=ledger_account_number)

    async def get_sorting_groups(self, store_id: str | int) -> list[Any]:
        """Get sorting groups for a store."""
        client = await self._ensure_client()
        return await client.get_sorting_groups(store_id=store_id)

    # Purchase History
    async def get_purchase_history(
        self,
        year: int | None = None,
        month: int | None = None,
    ) -> Any:
        """Get purchase history."""
        client = await self._ensure_client()
        return await client.get_purchase_history(year=year, month=month)