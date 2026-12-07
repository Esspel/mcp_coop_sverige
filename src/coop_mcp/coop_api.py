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
        offset: int = 0,
        category: str | None = None,
        meal_type: str | None = None,
        difficulty: str | None = None,
        max_time: int | None = None,
        min_rating: float | None = None,
        special_diet: list[str] | None = None,
        ingredients: list[str] | None = None,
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
            max_time_minutes=max_time,
            min_rating=min_rating,
            special_diet=special_diet,
            limit=limit,
            sort_by=sort_by,
            must=must,
            should=should,
            must_not=must_not,
        )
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

    async def delete_shopping_list(self, shopping_list_id: str | int) -> dict[str, Any]:
        """Delete a shopping list."""
        client = await self._ensure_client()
        return await client.delete_shopping_list(shopping_list_id=shopping_list_id)

    async def execute_shopping_list_actions(self, actions: list[dict[str, Any]]) -> Any:
        """Execute batch shopping list actions."""
        client = await self._ensure_client()
        return await client.execute_shopping_list_actions(actions=actions)

    async def add_item_to_shopping_list(
        self,
        shopping_list_id: str | int,
        product_id: str | None = None,
        product_name: str | None = None,
        quantity: float = 1,
        unit: str | None = None,
        note: str | None = None,
        recipe_id: int | str | None = None,
        ingredient_index: int | None = None,
    ) -> Any:
        """Add item to shopping list."""
        client = await self._ensure_client()
        return await client.add_item_to_shopping_list(
            shopping_list_id=shopping_list_id,
            product_id=product_id,
            product_name=product_name,
            quantity=quantity,
            unit=unit,
            note=note,
            recipe_id=recipe_id,
            ingredient_index=ingredient_index,
        )

    async def update_item_in_shopping_list(
        self,
        shopping_list_id: str | int,
        item_id: str | int,
        product_id: str | None = None,
        product_name: str | None = None,
        quantity: float | None = None,
        unit: str | None = None,
        note: str | None = None,
        checked: bool | None = None,
    ) -> Any:
        """Update item in shopping list."""
        client = await self._ensure_client()
        return await client.update_item_in_shopping_list(
            shopping_list_id=shopping_list_id,
            item_id=item_id,
            product_id=product_id,
            product_name=product_name,
            quantity=quantity,
            unit=unit,
            note=note,
            checked=checked,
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

    # Personal Offers
    async def get_personal_offers(self) -> list[Any]:
        """Get personal offers."""
        client = await self._ensure_client()
        return await client.get_personal_offers()

    async def activate_offer(self, identifier: str) -> dict[str, Any]:
        """Activate a personal offer."""
        client = await self._ensure_client()
        return await client.activate_offer(identifier=identifier)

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