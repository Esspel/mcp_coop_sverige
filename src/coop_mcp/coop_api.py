"""Wrapper around coop-api library's CoopAsyncClient."""

from __future__ import annotations

from typing import Any

import aiohttp
from coop_api import CoopAsyncClient as CoopAsyncClientBase  # type: ignore[import-untyped]
from coop_api.exceptions import CoopAPIError as CoopAPIErrorBase
from coop_api.exceptions import CoopAuthError, CoopNotFoundError, CoopConnectionError


class CoopAPIError(Exception):
    """Custom exception for Coop API errors."""

    pass


class CoopAsyncClient:
    """Wrapper providing the interface expected by the MCP service layer.

    This is a thin wrapper that delegates all API calls to the coop-api library.
    Local filtering logic has been removed - filtering should be done server-side.
    """

    def __init__(
        self, api_key: str, session: aiohttp.ClientSession | None = None, session_cookie: str = ""
    ) -> None:
        """Initialize the wrapper.

        Args:
            api_key: Coop subscription key
            session: Optional aiohttp session (will create one if not provided)
            session_cookie: Session cookie for authentication (optional, for member features)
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
        """Close the underlying client and session."""
        if self._client:
            await self._client.close()
            self._client = None
        if self._session:
            await self._session.close()
            self._session = None

    async def __aenter__(self) -> "CoopAsyncClient":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object | None,
    ) -> None:
        await self.close()

    # Recipe search - uses public endpoint (no auth required)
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
        """Search recipes using public endpoint (no session cookie required)."""
        client = await self._ensure_client()
        # Pass all supported parameters to the underlying library
        categories = [category] if category else None
        result = await client.search_recipes(
            query=query,
            categories=categories,
            limit=limit,
        )
        return result if isinstance(result, dict) else {}

    # Recipe detail - uses public endpoint (no auth required)
    async def get_recipe_by_id(self, recipe_id: int | str) -> dict[str, Any]:
        """Get recipe by ID using public endpoint."""
        client = await self._ensure_client()
        result = await client.get_recipe_by_id(recipe_id)
        return result if isinstance(result, dict) else {}

    async def get_recipes_by_external_ids(
        self, external_ids: list[int | str]
    ) -> list[dict[str, Any]]:
        """Get multiple recipes by external IDs using public endpoint."""
        client = await self._ensure_client()
        result = await client.get_recipes_by_external_ids(external_ids)
        return result if isinstance(result, list) else []

    # Category and filter metadata - uses public endpoint
    async def get_all_categories(self) -> list[str]:
        """Get all categories."""
        client = await self._ensure_client()
        result = await client.search_recipes(query="")
        raw = getattr(result, "raw", result)
        facets_dict: dict[str, list[dict[str, Any]]] = {}
        if isinstance(raw, dict):
            facets = raw.get("results", {}).get("facets", [])
            for facet in facets:
                name = facet.get("name")
                if name:
                    facets_dict[name] = facet.get("values", [])
        return [
            c.get("value", "") for c in facets_dict.get("category", []) if c.get("value")
        ]

    async def get_filter_metadata(self) -> dict[str, list[str]]:
        """Get filter metadata (categories, meal types, difficulties, special diets)."""
        client = await self._ensure_client()
        result = await client.search_recipes(query="")
        raw = getattr(result, "raw", result)
        facets_dict: dict[str, list[dict[str, Any]]] = {}
        if isinstance(raw, dict):
            facets = raw.get("results", {}).get("facets", [])
            for facet in facets:
                name = facet.get("name")
                if name:
                    facets_dict[name] = facet.get("values", [])
        return {
            "categories": [
                c.get("value", "") for c in facets_dict.get("category", []) if c.get("value")
            ],
            "meal_types": [
                c.get("value", "") for c in facets_dict.get("meal_type", []) if c.get("value")
            ],
            "difficulties": [
                c.get("value", "") for c in facets_dict.get("difficulty", []) if c.get("value")
            ],
            "special_diets": [
                c.get("value", "") for c in facets_dict.get("special_diet", []) if c.get("value")
            ],
        }

    # ------------------------------------------------------------------
    # Static helpers for filter metadata extraction
    # ------------------------------------------------------------------

    @staticmethod
    def extract_categories(data: dict[str, Any]) -> list[str]:
        """Extract unique category names from search response facets.

        Expects data["results"]["facets"] to be a list of dicts, each with a
        "values" key containing a list of dicts with a "name" key.
        Only extracts from facets with name == "category".
        """
        categories: list[str] = []
        seen: set[str] = set()
        results = data.get("results", {})
        facets = results.get("facets", [])
        for facet in facets:
            if facet.get("name") == "category":
                for value in facet.get("values", []):
                    name = value.get("name")
                    if name and name not in seen:
                        seen.add(name)
                        categories.append(name)
        return categories

    @staticmethod
    def extract_meal_types(data: dict[str, Any]) -> list[str]:
        """Extract unique meal type names from search response facets."""
        meal_types: list[str] = []
        seen: set[str] = set()
        results = data.get("results", {})
        facets = results.get("facets", [])
        for facet in facets:
            if facet.get("name") == "meal_type":
                for value in facet.get("values", []):
                    name = value.get("name")
                    if name and name not in seen:
                        seen.add(name)
                        meal_types.append(name)
        return meal_types

    @staticmethod
    def extract_difficulties(data: dict[str, Any]) -> list[str]:
        """Extract unique difficulty names from search response facets."""
        difficulties: list[str] = []
        seen: set[str] = set()
        results = data.get("results", {})
        facets = results.get("facets", [])
        for facet in facets:
            if facet.get("name") == "difficulty":
                for value in facet.get("values", []):
                    name = value.get("name")
                    if name and name not in seen:
                        seen.add(name)
                        difficulties.append(name)
        return difficulties

    @staticmethod
    def extract_special_diets(data: dict[str, Any]) -> list[str]:
        """Extract unique special diet names from search response facets."""
        special_diets: list[str] = []
        seen: set[str] = set()
        results = data.get("results", {})
        facets = results.get("facets", [])
        for facet in facets:
            if facet.get("name") == "special_diet":
                for value in facet.get("values", []):
                    name = value.get("name")
                    if name and name not in seen:
                        seen.add(name)
                        special_diets.append(name)
        return special_diets

    # Store lookup - uses public endpoint
    async def get_stores_by_coordinates(self, lat: float, lon: float) -> list[dict[str, Any]]:
        """Get stores by coordinates using public endpoint."""
        client = await self._ensure_client()
        result = await client.get_stores_by_coordinates(lat, lon)
        return result if isinstance(result, list) else []

    async def get_store_info(self, store_id: str) -> dict[str, Any]:
        """Get store info using public endpoint."""
        client = await self._ensure_client()
        result = await client.get_store_info(store_id)
        return result if isinstance(result, dict) else {}

    # Loyalty/Bonus - requires authentication
    async def get_loyalty_balance(self) -> dict[str, Any]:
        """Get loyalty points balance (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_loyalty_balance()
        return result if isinstance(result, dict) else {}

    async def get_loyalty_transactions(self, limit: int = 50) -> list[dict[str, Any]]:
        """Get loyalty transactions (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_loyalty_transactions(limit=limit)
        return result if isinstance(result, list) else []

    async def get_loyalty_timeline(self) -> list[dict[str, Any]]:
        """Get loyalty timeline (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_loyalty_timeline()
        return result if isinstance(result, list) else []

    # Shopping list - requires authentication
    async def get_shopping_lists(self) -> list[dict[str, Any]]:
        """Get shopping lists (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_shopping_lists()
        return result if isinstance(result, list) else []

    async def get_shopping_list(self, shopping_list_id: str | int) -> dict[str, Any]:
        """Get shopping list by ID (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_shopping_list(shopping_list_id)
        return result if isinstance(result, dict) else {}

    async def create_shopping_list(self, name: str) -> dict[str, Any]:
        """Create shopping list (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.create_shopping_list(name)
        return result if isinstance(result, dict) else {}

    async def add_shopping_list_item(
        self, shopping_list_id: str | int, item_data: dict[str, Any]
    ) -> dict[str, Any]:
        """Add item to shopping list (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.add_shopping_list_item(shopping_list_id, item_data)
        return result if isinstance(result, dict) else {}

    async def update_shopping_list_item(
        self, shopping_list_id: str | int, item_id: str | int, item_data: dict[str, Any]
    ) -> dict[str, Any]:
        """Update shopping list item (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.update_shopping_list_item(shopping_list_id, item_id, item_data)
        return result if isinstance(result, dict) else {}

    async def delete_shopping_list_item(
        self, shopping_list_id: str | int, item_id: str | int
    ) -> dict[str, Any]:
        """Delete shopping list item (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.delete_shopping_list_item(shopping_list_id, item_id)
        return result if isinstance(result, dict) else {}

    async def delete_shopping_list(self, shopping_list_id: str | int) -> dict[str, Any]:
        """Delete shopping list (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.delete_shopping_list(shopping_list_id)
        return result if isinstance(result, dict) else {}

    async def execute_shopping_list_actions(
        self, actions: list[dict[str, Any]]
    ) -> Any:
        """Execute action batch on shopping lists (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.execute_shopping_list_actions(actions)
        return result

    # Personal offers - requires authentication
    async def get_personal_offers(self, limit: int = 50) -> list[dict[str, Any]]:
        """Get personal offers (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_personal_offers(limit=limit)
        return result if isinstance(result, list) else []

    async def activate_offer(self, offer_id: str) -> dict[str, Any]:
        """Activate an offer (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.activate_offer(offer_id)
        return result if isinstance(result, dict) else {}

    async def deactivate_offer(self, offer_id: str) -> dict[str, Any]:
        """Deactivate an offer (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.deactivate_offer(offer_id)
        return result if isinstance(result, dict) else {}

    # Store offers - public endpoint
    async def get_store_offers(self) -> list[dict[str, Any]]:
        """Get store offers (public endpoint)."""
        client = await self._ensure_client()
        result = await client.get_store_offers()
        return result if isinstance(result, list) else []

    # Purchase history - requires authentication
    async def get_purchase_history(self, year: int, month: int) -> list[dict[str, Any]]:
        """Get purchase history (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_purchase_history(year, month)
        return result if isinstance(result, list) else []