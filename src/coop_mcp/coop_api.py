"""Coop search API client."""

from __future__ import annotations

import time
from typing import Any, cast

import httpx

from .config import (
    COOP_API_BASE_URL,
    COOP_API_VERSION,
    COOP_RECIPE_API_BASE_URL,
    COOP_RECIPE_API_VERSION,
    COOP_SEARCH_PATH,
    HTTP_TIMEOUT,
    MAX_RETRIES,
    RETRY_BACKOFF_SECONDS,
)


class CoopAPIError(Exception):
    """Raised for HTTP errors or missing subscription key."""


class CoopAPIClient:
    """Client for the Coop personalization search API."""

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise CoopAPIError("COOP_SUBSCRIPTION_KEY is not set")
        self._api_key = api_key
        self._client = httpx.Client(timeout=HTTP_TIMEOUT)

    @property
    def api_url(self) -> str:
        return f"{COOP_API_BASE_URL}{COOP_SEARCH_PATH}?api-version={COOP_API_VERSION}&direct=false"

    def search(
        self,
        query: str | None = None,
        ingredients: list[str] | None = None,
        category: str | None = None,
        meal_type: str | None = None,
        difficulty: str | None = None,
        max_time_minutes: int | None = None,
        min_rating: float | None = None,
        special_diet: list[str] | None = None,
        limit: int | None = None,
        sort_by: str | None = None,
        # Advanced filter model
        must: list[dict[str, Any]] | None = None,
        should: list[dict[str, Any]] | None = None,
        must_not: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Search recipes with comprehensive filtering support.

        Args:
            query: Free text search term (max 200 chars).
            ingredients: List of ingredient names to filter by (should match).
            category: Recipe category name to filter by (must match).
            meal_type: Meal type (e.g., "Middag", "Frukost", "Brunch", "Efterrätt").
            difficulty: Difficulty level ("Enkel", "Snabb").
            max_time_minutes: Maximum cooking time in minutes.
            min_rating: Minimum average rating (0-5).
            special_diet: Special diet filters (e.g., "Nötfritt", "Laktosfritt",
                       "Glutenfritt", "Veganskt").
            limit: Maximum number of results to return.
            sort_by: Sort order (not directly supported by API, for future use).
            must: All conditions must be satisfied (AND).
            should: At least one condition must be satisfied (OR).
            must_not: No condition must be satisfied (NOT).

        Returns:
            API response dict with results, items, facets, and metadata.
        """
        from .config import MAX_LIMIT, MAX_QUERY_LENGTH

        # Build request body
        body: dict[str, Any] = {
            "session": {},
            "user": {
                "dyid": None,
                "active_consent_accepted": True,
                "dyid_server": None,
            },
            "resultsOptions": {
                "facets": [
                    {"attributeName": "categories", "type": "distinct"},
                    {"attributeName": "ingredients", "type": "distinct"},
                ]
            },
        }

        # Add query if provided (respect max length)
        if query:
            body["query"] = (
                query[:MAX_QUERY_LENGTH] if len(query) > MAX_QUERY_LENGTH else query
            )

        # Build filters list - Coop API uses a single filters array with AND semantics.
        # For filters using the same attributeName (e.g., "categories"), we combine
        # values with OR semantics. Different attributes are combined with AND.
        filters_by_attr: dict[str, list[str]] = {}

        def add_filter(attr: str, value: str) -> None:
            if attr not in filters_by_attr:
                filters_by_attr[attr] = []
            if value not in filters_by_attr[attr]:
                filters_by_attr[attr].append(value)

        # Category filter
        if category:
            add_filter("categories", category)

        # Meal type filter
        if meal_type:
            add_filter("categories", meal_type)

        # Difficulty filter
        if difficulty:
            add_filter("categories", difficulty)

        # Special diet filters
        if special_diet:
            for diet in special_diet:
                add_filter("categories", diet)

        # Convert grouped filters to API format
        filters = [
            {"attributeName": attr, "values": values}
            for attr, values in filters_by_attr.items()
        ]

        # Ingredient filter: we apply locally with OR semantics (recipe must contain
        # at least one of the requested ingredients). Don't send to API to avoid
        # conflicting filter semantics.

        # Apply advanced filter model - must (AND)
        if must:
            for condition in must:
                filters.append(condition)

        if filters:
            body["filters"] = filters

        result = self._post(body)

        # Track original total from API before any local filtering
        original_total = result.get("results", {}).get("count", 0)

        # Post-process for must (AND), must_not (NOT), should (OR), min_rating,
        # max_time_minutes (not supported by API)
        local_filters_applied = []
        if must:
            local_filters_applied.append("must")
            result = self._apply_must_filter(result, must)
        if must_not:
            local_filters_applied.append("must_not")
            result = self._apply_must_not_filter(result, must_not)
        if should:
            local_filters_applied.append("should")
            result = self._apply_should_filter(result, should)
        # Apply ingredients filter locally with OR semantics
        if ingredients:
            local_filters_applied.append("ingredients")
            result = self._apply_ingredients_filter(result, ingredients)
        if min_rating is not None or max_time_minutes is not None:
            local_filters_applied.append("rating_time")
            result = self._post_filter_results(result, min_rating, max_time_minutes)

        # Apply limit
        if limit is not None:
            limit = min(max(limit, 1), MAX_LIMIT)
            items = result.get("results", {}).get("items", [])
            if len(items) > limit:
                result["results"]["items"] = items[:limit]
                result["results"]["returned"] = limit

        # Add metadata about filtering
        result["_meta"] = {
            "total_hits": original_total,
            "returned": result.get("results", {}).get(
                "returned", len(result.get("results", {}).get("items", []))
            ),
            "active_filters": {
                "query": query,
                "ingredients": ingredients,
                "category": category,
                "meal_type": meal_type,
                "difficulty": difficulty,
                "special_diet": special_diet,
                "max_time_minutes": max_time_minutes,
                "min_rating": min_rating,
                "must": must,
                "should": should,
                "must_not": must_not,
            },
            "local_filtering_applied": local_filters_applied,
            "limitations": [
                "sort_by not supported by API",
                "should (OR) applied locally after API call",
                "must_not (NOT) applied locally after API call",
                "min_rating applied locally after API call",
                "max_time_minutes applied locally after API call",
            ] if local_filters_applied else ["sort_by not supported by API"],
        }

        return result

    def _apply_must_not_filter(
        self,
        data: dict[str, Any],
        must_not: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Apply must_not (NOT) filtering locally since API doesn't support it."""
        results = data.get("results") or {}
        items = results.get("items") or []
        filtered_items = []

        for item in items:
            exclude = False
            for condition in must_not:
                attr = condition.get("attributeName")
                values = condition.get("values", [])
                item_values = item.get(attr, [])
                if isinstance(item_values, str):
                    item_values = [item_values]
                if any(v in item_values for v in values):
                    exclude = True
                    break
            if not exclude:
                filtered_items.append(item)

        results["items"] = filtered_items
        results["returned"] = len(filtered_items)
        data["results"] = results
        return data

    def _apply_must_filter(
        self,
        data: dict[str, Any],
        must: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Apply must (AND) filtering locally — all conditions must match.

        Coop API's filters array already applies AND semantics, but this local
        pass guarantees correct behavior for complex filter structures where
        conditions may span multiple attribute values.
        """
        results = data.get("results") or {}
        items = results.get("items") or []
        filtered_items = []

        for item in items:
            include = True
            for condition in must:
                attr = condition.get("attributeName")
                values = condition.get("values", [])
                item_values = item.get(attr, [])
                if isinstance(item_values, str):
                    item_values = [item_values]
                if not any(v in item_values for v in values):
                    include = False
                    break
            if include:
                filtered_items.append(item)

        results["items"] = filtered_items
        results["returned"] = len(filtered_items)
        data["results"] = results
        return data

    def _apply_should_filter(
        self,
        data: dict[str, Any],
        should: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Apply should (OR) filtering with relevance ranking.

        Should uses OR semantics: at least one Should condition must match
        when Should conditions are specified. Items matching none are excluded.
        Items matching more conditions rank higher.
        """
        results = data.get("results") or {}
        items = results.get("items") or []

        if not items or not should:
            return data

        # Calculate relevance score for each item
        scored_items = []
        for item in items:
            score = 0
            for condition in should:
                attr = condition.get("attributeName")
                values = condition.get("values", [])
                item_values = item.get(attr, [])
                if isinstance(item_values, str):
                    item_values = [item_values]
                if any(v in item_values for v in values):
                    score += 1
            # Only keep items that match at least one should condition
            if score > 0:
                scored_items.append((score, item))

        # Sort by relevance score descending (highest match count first)
        scored_items.sort(key=lambda x: x[0], reverse=True)

        # Extract sorted items
        sorted_items = [item for score, item in scored_items]

        results["items"] = sorted_items
        results["returned"] = len(sorted_items)
        data["results"] = results
        return data

    def _get_recipe_ingredients_batch(
        self,
        recipe_ids: list[int | str],
    ) -> dict[int | str, list[dict[str, Any]]]:
        """Fetch ingredient data for multiple recipes via the batch detail API.

        Returns a mapping from recipe_id -> list of ingredient dicts
        with 'name' field (lowercased for case-insensitive matching).
        Empty list if ingredients not available.
        """
        if not recipe_ids:
            return {}

        details = self.get_recipes_by_external_ids(recipe_ids)
        ingredient_map: dict[int | str, list[dict[str, Any]]] = {}

        for detail in details:
            recipe_id = detail.get("id")
            if recipe_id is None:
                continue

            # Extract ingredients from recipePart
            parts = detail.get("recipePart") or []
            all_ingredients: list[dict[str, Any]] = []
            for part in parts:
                for ing in part.get("ingredients") or []:
                    all_ingredients.append({
                        "name": ing.get("name", "").lower(),
                    })
            ingredient_map[recipe_id] = all_ingredients

        return ingredient_map

    def _apply_ingredients_filter(
        self,
        data: dict[str, Any],
        ingredients: list[str],
    ) -> dict[str, Any]:
        """Apply ingredients filter: recipe must contain at least one
        of the requested ingredients (OR semantics).

        Fetches ingredient data from the Coop detail API via
        get_recipes_by_external_ids since the search API does not
        return ingredient information.
        """
        results = data.get("results") or {}
        items = results.get("items") or []
        if not items:
            results["items"] = []
            results["returned"] = 0
            data["results"] = results
            return data

        # Collect recipe IDs from search results
        recipe_ids: list[int | str] = []
        for item in items:
            rid = item.get("id")
            if rid is not None:
                recipe_ids.append(rid)

        # Fetch ingredient data for all recipes in this search batch
        ingredient_map = self._get_recipe_ingredients_batch(recipe_ids)

        filtered_items = []
        for item in items:
            recipe_id = item.get("id")
            item_ingredients = ingredient_map.get(recipe_id, [])
            # Normalise ingredient names to lowercase for matching
            item_ingredient_names = [ing["name"] for ing in item_ingredients]

            # Check if at least one requested ingredient is in the recipe (OR semantics)
            if any(
                ing.lower() in item_ingredient_names for ing in ingredients
            ):
                filtered_items.append(item)

        results["items"] = filtered_items
        results["returned"] = len(filtered_items)
        data["results"] = results
        return data

    def _post_filter_results(
        self,
        data: dict[str, Any],
        min_rating: float | None = None,
        max_time_minutes: int | None = None,
    ) -> dict[str, Any]:
        """Post-filter results for criteria not supported by the API."""
        results = data.get("results") or {}
        items = results.get("items") or []
        filtered_items = []

        for item in items:
            # Filter by rating
            if min_rating is not None:
                rating = item.get("average_rating")
                if rating is None or rating < min_rating:
                    continue

            # Filter by cooking time (parse from string like "30 min" or "45 minuter")
            if max_time_minutes is not None:
                time_str = item.get("cooking_time") or item.get("total_time") or ""
                if time_str:
                    import re
                    match = re.search(r"(\d+)", time_str)
                    if match:
                        time_min = int(match.group(1))
                        if time_min > max_time_minutes:
                            continue

            filtered_items.append(item)

        results["items"] = filtered_items
        results["returned"] = len(filtered_items)
        data["results"] = results
        return data

    def get_all_categories(self) -> list[str]:
        """Return all distinct category names from the facets across all facet groups."""
        data = self.search()
        return self.extract_all_categories(data)

    @staticmethod
    def extract_all_categories(data: dict[str, Any]) -> list[str]:
        """Extract all unique category names from all facet groups."""
        results = data.get("results") or {}
        names: list[str] = []
        for facet in results.get("facets") or []:
            for item in facet.get("values") or []:
                if isinstance(item, dict):
                    name = item.get("item") or item.get("name")
                    if name and name not in names:
                        names.append(name)
                    # Also check nested categories
                    for sub_cat in item.get("categories") or []:
                        if isinstance(sub_cat, dict):
                            sub_name = sub_cat.get("item") or sub_cat.get("name")
                            if sub_name and sub_name not in names:
                                names.append(sub_name)
        return sorted(names)

    @staticmethod
    def extract_categories(data: dict[str, Any]) -> list[str]:
        """Extract category names from the first facet group (backward compatibility)."""
        results = data.get("results") or {}
        names: list[str] = []
        for facet in results.get("facets") or []:
            for item in facet.get("values") or []:
                name = item.get("item") or item.get("name")
                if name and name not in names:
                    names.append(name)
        return names

    def get_filter_metadata(self) -> dict[str, Any]:
        """Get available filter values and metadata from the API facets."""
        data = self.search()
        return self._extract_filter_metadata(data)

    @staticmethod
    def _extract_filter_metadata(data: dict[str, Any]) -> dict[str, Any]:
        """Extract filter metadata from search response facets."""
        results = data.get("results") or {}
        metadata: dict[str, list[dict[str, Any]]] = {
            "categories": [],
            "meal_types": [],
            "difficulties": [],
            "special_diets": [],
            "ingredients": [],
            "cooking_methods": [],
            "occasions": [],
            "world_cuisines": [],
            "vegetarian_types": [],
        }

        for facet in results.get("facets") or []:
            facet_name = facet.get("item") or facet.get("name")
            if not facet_name:
                continue

            values = []
            for item in facet.get("categories") or []:
                if isinstance(item, dict):
                    val = {
                        "name": item.get("item") or item.get("name"),
                        "count": item.get("count", 0),
                    }
                    values.append(val)

            # Map facet groups to metadata categories
            if "Typ av rätt" in facet_name or "kategori" in facet_name.lower():
                metadata["categories"].extend(values)
            elif "Måltid" in facet_name:
                metadata["meal_types"].extend(values)
            elif "Svårighetsgrad" in facet_name:
                metadata["difficulties"].extend(values)
            elif "Specialkost" in facet_name:
                metadata["special_diets"].extend(values)
            elif "Ingrediens" in facet_name:
                metadata["ingredients"].extend(values)
            elif "Tillagningssätt" in facet_name:
                metadata["cooking_methods"].extend(values)
            elif "Tillfälle" in facet_name:
                metadata["occasions"].extend(values)
            elif "Världens mat" in facet_name:
                metadata["world_cuisines"].extend(values)
            elif "Vegetariskt" in facet_name:
                metadata["vegetarian_types"].extend(values)

        # Sort by count descending
        for key in metadata:
            metadata[key].sort(key=lambda x: x.get("count", 0), reverse=True)

        return metadata

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = self.api_url
        last_error: Exception | None = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = self._client.post(
                    url,
                    json=payload,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                        "Ocp-Apim-Subscription-Key": self._api_key,
                    },
                )
                if response.status_code == 401:
                    raise CoopAPIError("Coop API returned 401 Unauthorized")
                response.raise_for_status()
                return cast(dict[str, Any], response.json())
            except httpx.HTTPStatusError as exc:
                raise CoopAPIError(f"Coop API HTTP error {exc.response.status_code}") from exc
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_BACKOFF_SECONDS * (2**attempt))
        raise CoopAPIError(f"Coop API request failed: {last_error}")

    def get_recipe_by_id(self, recipe_id: int | str) -> dict[str, Any]:
        """Get a full recipe by its external ID (the numeric Coop recipe ID).

        Uses Coop's dedicated recipe detail endpoint which returns all
        parts, ingredients, and cooking instructions.

        Args:
            recipe_id: The numeric externalId of the recipe (not the search result id).

        Returns:
            Full recipe detail dict with recipePart, ingredients, cookingInstructions, etc.
        """
        url = (
            f"{COOP_RECIPE_API_BASE_URL}/recipes/{recipe_id}"
            f"?api-version={COOP_RECIPE_API_VERSION}"
        )
        response = self._client.get(
            url,
            headers={
                "Accept": "application/json",
                "Ocp-Apim-Subscription-Key": self._api_key,
            },
        )
        response.raise_for_status()
        return cast(dict[str, Any], response.json())

    def get_recipes_by_external_ids(self, external_ids: list[int | str]) -> list[dict[str, Any]]:
        """Get multiple recipes by their external IDs in one request.

        Args:
            external_ids: List of numeric externalIds of recipes.

        Returns:
            List of full recipe detail dicts (preserves order; missing return empty dict).
        """
        if not external_ids:
            return []
        ids_param = ",".join(str(i) for i in external_ids)
        url = (
            f"{COOP_RECIPE_API_BASE_URL}/recipes?recipeIds={ids_param}"
            f"&api-version={COOP_RECIPE_API_VERSION}"
        )
        response = self._client.get(
            url,
            headers={
                "Accept": "application/json",
                "Ocp-Apim-Subscription-Key": self._api_key,
            },
        )
        response.raise_for_status()
        return cast(list[dict[str, Any]], response.json())
