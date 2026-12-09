"""Wrapper around coop-api library's CoopAsyncClient."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
from coop_api import CoopAsyncClient as CoopAsyncClientBase
from coop_api.exceptions import CoopAPIError

logger = logging.getLogger(__name__)


def _to_dict(obj: Any) -> dict[str, Any]:
    """Convert an upstream dataclass/dict to a plain dict (never silently {} for models)."""
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        dumped = obj.model_dump()
        return dumped if isinstance(dumped, dict) else {}
    if hasattr(obj, "to_dict"):
        dumped = obj.to_dict()
        return dumped if isinstance(dumped, dict) else {}
    return {}


class CoopAsyncClient:
    """Wrapper providing the interface expected by the MCP service layer.

    This is a thin wrapper that delegates all API calls to the coop-api library.
    Local filtering logic has been removed - filtering should be done server-side.
    The underlying coop-api library handles subscription keys internally based on the API endpoint.
    """

    def __init__(
        self, session: aiohttp.ClientSession | None = None, session_cookie: str = ""
    ) -> None:
        """Initialize the wrapper.

        Args:
            session: Optional aiohttp session (will create one if not provided)
            session_cookie: Session cookie for authentication (optional, for member features)
        """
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
        """Search recipes using public endpoint (no session cookie required).

        Note: Upstream library only supports query and category filters server-side.
        Other filters (ingredients, meal_type, difficulty, etc.) are applied client-side.
        """
        client = await self._ensure_client()
        categories = [category] if category else None
        result = await client.search_recipes(query=query, categories=categories)
        raw = getattr(result, "raw", result)
        if not isinstance(raw, dict):
            return {}

        # Client-side filtering for parameters upstream doesn't support
        items = raw.get("results", {}).get("items", [])

        if ingredients:
            items = [
                item
                for item in items
                if any(ing.lower() in (item.get("name") or "").lower() for ing in ingredients)
            ]

        if meal_type:
            items = [
                item
                for item in items
                if any(mt.lower() in (item.get("meal_type") or "").lower() for mt in meal_type)
            ]

        if difficulty:
            items = [
                item
                for item in items
                if difficulty.lower() in (item.get("difficulty") or "").lower()
            ]

        if max_time_minutes is not None:
            items = [
                item
                for item in items
                if (item.get("cooking_time") or 0) <= max_time_minutes
            ]

        if min_rating is not None:
            items = [
                item
                for item in items
                if (item.get("average_rating") or 0) >= min_rating
            ]

        if special_diet:
            items = [
                item
                for item in items
                if any(sd.lower() in (item.get("special_diet") or "").lower() for sd in special_diet)
            ]

        # Apply limit
        if limit:
            items = items[:limit]

        # Rebuild response with filtered items
        raw["results"]["items"] = items
        raw["results"]["count"] = len(items)
        return raw

    # Global search - uses public endpoint
    async def global_search(
        self,
        query: str = "",
        store: str = "253000",
        results_take: int = 4,
        stores_take: int = 4,
        editorial_take: int = 4,
        pointshop_take: int = 6,
        recipes_take: int = 5,
        recipes_is_food_box: bool = False,
    ) -> dict[str, Any]:
        """Global search across products, recipes, and articles using public endpoint."""
        client = await self._ensure_client()
        result = await client.global_search(
            query=query,
            store=store,
            results_take=results_take,
            stores_take=stores_take,
            editorial_take=editorial_take,
            pointshop_take=pointshop_take,
            recipes_take=recipes_take,
            recipes_is_food_box=recipes_is_food_box,
        )
        return result.raw if hasattr(result, "raw") else {}

    # Recipe detail - uses public endpoint (no auth required)
    async def get_recipe_by_id(self, recipe_id: int | str) -> dict[str, Any]:
        """Get recipe by ID using public endpoint."""
        client = await self._ensure_client()
        result = await client.get_recipe_by_id(recipe_id)
        if hasattr(result, "to_dict"):
            return result.to_dict()
        return _to_dict(result)

    async def get_recipes_by_external_ids(
        self, external_ids: list[int | str]
    ) -> list[dict[str, Any]]:
        """Get multiple recipes by external IDs.

        shortcut: upstream joins IDs as ``recipeIds=a,b`` which Coop rejects
        with 400 ("The value 'a,b' is not valid"), so fetch individually and
        let callers keep successes when one ID fails.
        """
        client = await self._ensure_client()
        results: list[dict[str, Any]] = []
        errors: list[str] = []
        for external_id in external_ids:
            try:
                detail = _to_dict(await client.get_recipe_by_id(external_id))
            except CoopAPIError as exc:
                logger.warning("get_recipe_by_id(%s) failed: %s", str(external_id).replace(chr(13), " ").replace(chr(10), " ")[:50], str(exc).replace(chr(13), " ").replace(chr(10), " ")[:200])
                errors.append(f"{str(external_id)[:50]}: {str(exc)[:200]}")
                continue
            if detail:
                # Surface external id so service doesn't confuse internal/external.
                detail.setdefault("external_id", external_id)
                results.append(detail)
        if errors and not results:
            raise CoopAPIError("; ".join(errors))
        return results

    # Category and filter metadata - uses public endpoint
    @staticmethod
    def _facet_names(raw: Any, facet_names: tuple[str, ...]) -> list[str]:
        """Extract names from real facets: {name, items:[{item, categories:[{item}]}]}.

        Also accepts legacy {name, values:[{value|name}]} so unit fixtures and
        upstream changes don't silently yield []. Unknown facets (only
        "categories" is actually returned by search) are logged, not hidden.
        """
        if not isinstance(raw, dict):
            raise CoopAPIError(f"Could not interpret recipe search response for facets: {type(raw).__name__}")
        facets = raw.get("results", {}).get("facets") or []
        names: list[str] = []
        seen: set[str] = set()

        def _add(name: Any) -> None:
            if isinstance(name, str) and name and name not in seen:
                seen.add(name)
                names.append(name)

        def _walk(nodes: Any) -> None:
            for node in nodes or []:
                if not isinstance(node, dict):
                    continue
                _add(node.get("item") or node.get("value") or node.get("name"))
                _walk(node.get("categories"))

        for facet in facets:
            if not isinstance(facet, dict):
                continue
            facet_name = facet.get("name") or facet.get("attributeName") or ""
            if facet_name not in facet_names:
                logger.debug("Ignoring unexpected facet %r", facet_name)
                continue
            _walk(facet.get("items") or facet.get("values") or [])
        return names

    async def get_all_categories(self) -> list[str]:
        """Get all categories."""
        client = await self._ensure_client()
        result = await client.search_recipes(query="")
        return self._facet_names(getattr(result, "raw", result), ("categories", "category"))

    async def get_filter_metadata(self) -> dict[str, list[str]]:
        """Get filter metadata. Only ``categories`` facet is returned upstream;
        other keys stay empty lists (documented, not faked)."""
        client = await self._ensure_client()
        result = await client.search_recipes(query="")
        raw = getattr(result, "raw", result)
        return {
            "categories": self._facet_names(raw, ("categories", "category")),
            "meal_types": self._facet_names(raw, ("meal_type", "mealTypes")),
            "difficulties": self._facet_names(raw, ("difficulty", "difficulties")),
            "special_diets": self._facet_names(raw, ("special_diet", "specialDiets")),
        }

    # ------------------------------------------------------------------
    # Static helpers for filter metadata extraction (delegate to _facet_names)
    # ------------------------------------------------------------------

    @staticmethod
    def _extract(data: dict[str, Any], *facet_names: str) -> list[str]:
        return CoopAsyncClient._facet_names(data, facet_names)

    @staticmethod
    def extract_categories(data: dict[str, Any]) -> list[str]:
        """Extract unique category names (real: facets[].items[].item, recursive)."""
        return CoopAsyncClient._extract(data, "categories", "category")

    @staticmethod
    def extract_meal_types(data: dict[str, Any]) -> list[str]:
        return CoopAsyncClient._extract(data, "meal_type", "mealTypes")

    @staticmethod
    def extract_difficulties(data: dict[str, Any]) -> list[str]:
        return CoopAsyncClient._extract(data, "difficulty", "difficulties")

    @staticmethod
    def extract_special_diets(data: dict[str, Any]) -> list[str]:
        return CoopAsyncClient._extract(data, "special_diet", "specialDiets")

    # Store lookup - uses public endpoint
    async def get_stores_by_coordinates(self, latitude: float, longitude: float) -> list[dict[str, Any]]:
        """Get stores by coordinates using public endpoint."""
        client = await self._ensure_client()
        result = await client.get_stores_by_coordinates(latitude, longitude)
        if isinstance(result, list):
            return [item.model_dump() if hasattr(item, "model_dump") else item for item in result]  # type: ignore
        return []

    async def get_store_info(self, ledger_account_number: str | int) -> dict[str, Any]:
        """Get store info using public endpoint. Requires 6-digit ledgerAccountNumber."""
        ledger = str(ledger_account_number).strip()
        if not (ledger.isdigit() and len(ledger) == 6):
            raise CoopAPIError(f"ledgerAccountNumber must be six digits, got {ledger_account_number!r}")
        client = await self._ensure_client()
        return _to_dict(await client.get_store_info(ledger))

    async def get_sorting_groups(self, store_ledger_account_number: str | int) -> list[dict[str, Any]]:
        """Get sorting groups for a store. Requires 6-digit ledger account number."""
        ledger = str(store_ledger_account_number).strip()
        if not (ledger.isdigit() and len(ledger) == 6):
            raise CoopAPIError(f"store ledger account number must be six digits, got {store_ledger_account_number!r}")
        client = await self._ensure_client()
        result = await client.get_sorting_groups(ledger)
        if isinstance(result, list):
            return [_to_dict(r) or r for r in result]
        if isinstance(result, dict):
            groups = result.get("sortingGroups") or result.get("groups") or result.get("items") or []
            return [g if isinstance(g, dict) else _to_dict(g) for g in groups]
        return []

    # Loyalty/Bonus - requires authentication
    async def get_loyalty_balance(self) -> dict[str, Any]:
        """Get loyalty points balance (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_loyalty_balance()
        return _to_dict(result)

    async def get_loyalty_summary_yearly(self, year: int | None = None) -> dict[str, Any]:
        """Get yearly loyalty summary (requires session cookie). Upstream has no year param; service validates/filters."""
        client = await self._ensure_client()
        return _to_dict(await client.get_loyalty_summary_yearly())

    async def get_loyalty_timeline(self) -> dict[str, Any]:
        """Get loyalty timeline (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_loyalty_timeline()
        if hasattr(result, "model_dump"):
            return result.model_dump()
        return {}

    # Shopping list - requires authentication
    async def get_shopping_lists(self) -> list[dict[str, Any]]:
        """Get shopping lists (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_shopping_lists()
        if isinstance(result, list):
            return [item.model_dump() if hasattr(item, "model_dump") else item for item in result]  # type: ignore
        return []

    async def create_shopping_list(self, name: str) -> dict[str, Any]:
        """Create shopping list (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.create_shopping_list(name)
        return _to_dict(result)

    async def delete_shopping_list(self, shopping_list_id: str | int) -> dict[str, Any]:
        """Delete shopping list (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.delete_shopping_list(shopping_list_id)
        return _to_dict(result)

    async def add_item_to_shopping_list(
        self,
        shopping_list_id: str | int,
        name: str,
        quantity: str | float | None = None,
        unit: str | None = None,
        placement: str | None = None,
    ) -> Any:
        """Add item to shopping list (requires session cookie)."""
        client = await self._ensure_client()
        return await client.add_item_to_shopping_list(
            shopping_list_id=shopping_list_id,
            name=name,
            quantity=quantity,
            unit=unit,
            placement=placement,
        )

    async def update_item_in_shopping_list(
        self,
        shopping_list_id: str | int,
        product_id: str | int,
        name: str | None = None,
        quantity: str | float | None = None,
        unit: str | None = None,
        placement: str | None = None,
        is_checked: bool | None = None,
        external_ingredient_id: str | int | None = None,
    ) -> Any:
        """Update shopping list item (requires session cookie)."""
        client = await self._ensure_client()
        return await client.update_item_in_shopping_list(
            shopping_list_id=shopping_list_id,
            product_id=product_id,
            name=name,
            quantity=quantity,
            unit=unit,
            placement=placement,
            is_checked=is_checked,
            external_ingredient_id=external_ingredient_id,
        )

    async def delete_item_from_shopping_list(
        self, shopping_list_id: str | int, product_id: str | int | list[str | int]
    ) -> Any:
        """Delete shopping list item (requires session cookie)."""
        client = await self._ensure_client()
        return await client.delete_item_from_shopping_list(
            shopping_list_id=shopping_list_id,
            product_id=product_id,
        )

    async def execute_shopping_list_actions(self, actions: list[dict[str, Any]]) -> Any:
        """Execute action batch on shopping lists (requires session cookie)."""
        client = await self._ensure_client()
        return await client.execute_shopping_list_actions(actions)

    # Personal offers - requires authentication
    async def get_personal_offers(
        self, store_ledger: str | int | None = None
    ) -> list[dict[str, Any]]:
        """Get personal offers (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_personal_offers(store_ledger=store_ledger)
        if isinstance(result, list):
            return [item.model_dump() if hasattr(item, "model_dump") else item for item in result]  # type: ignore
        return []

    async def activate_offer(self, identifier: str) -> dict[str, Any]:
        """Activate an offer (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.activate_offer(identifier)
        return _to_dict(result)

    async def deactivate_offer(self, identifier: str) -> dict[str, Any]:
        """Deactivate an offer (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.activate_offer(identifier)  # Same endpoint toggles
        return _to_dict(result)

    async def add_offer_to_shopping_list(
        self,
        shopping_list_id: str | int,
        offer: Any,
    ) -> Any:
        """Add an offer to a shopping list as a product row."""
        client = await self._ensure_client()
        return await client.add_offer_to_shopping_list(shopping_list_id, offer)

    # Store offers - public endpoint
    async def get_store_offers(self) -> list[dict[str, Any]]:
        """Get store offers (public endpoint)."""
        client = await self._ensure_client()
        result = await client.get_sorting_groups("")  # This may need a store ID
        if isinstance(result, list):
            return [item if isinstance(item, dict) else item.model_dump() for item in result]
        return []

    # Purchase history - requires authentication
    async def get_purchase_history(self, year: int, month: int) -> list[dict[str, Any]]:
        """Get purchase history (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_purchase_history(year=year, month=month)
        # PurchaseHistory has entries which are PurchaseHistoryEntry objects
        if hasattr(result, "entries"):
            return [entry.raw for entry in result.entries]
        return []

    # Favorite stores - requires authentication
    async def get_favorite_stores(self) -> list[dict[str, Any]]:
        """Get favorite stores (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_favorite_stores()
        if isinstance(result, list):
            return [item.model_dump() if hasattr(item, "model_dump") else item for item in result]  # type: ignore
        return []
