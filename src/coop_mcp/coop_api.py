"""Coop search API client."""

from __future__ import annotations

import time
from typing import Any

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
        limit: int | None = None,
    ) -> dict[str, Any]:
        """Search recipes, optionally with free text and/or filters.

        Args:
            query: Free text search term (max 200 chars).
            ingredients: List of ingredient names to filter by.
            category: Recipe category name to filter by.
            limit: Maximum number of results to return.

        Returns:
            API response dict with results, items, and facets.
        """
        from .config import MAX_QUERY_LENGTH, MAX_LIMIT

        # Build request body
        body: dict[str, Any] = {
            "session": {},
            "user": {
                "dyid": None,
                "active_consent_accepted": True,
                "dyid_server": None,
            },
            "resultsOptions": {"facets": [{"attributeName": "categories", "type": "distinct"}]},
        }

        # Add query if provided (respect max length)
        if query:
            body["query"] = query[:MAX_QUERY_LENGTH] if len(query) > MAX_QUERY_LENGTH else query

        # Build filters list
        filters = []
        if category:
            filters.append({"attributeName": "categories", "values": [category]})

        # Add ingredient filter if provided
        # Coop API supports ingredient filtering via the 'ingredients' attribute
        if ingredients:
            filters.append({"attributeName": "ingredients", "values": list(ingredients)})

        if filters:
            body["filters"] = filters

        return self._post(body)

    def categories(self) -> list[str]:
        """Return the distinct category names from the facets."""
        data = self.search()
        return self.extract_categories(data)

    @staticmethod
    def extract_categories(data: dict[str, Any]) -> list[str]:
        results = data.get("results") or {}
        names: list[str] = []
        for facet in results.get("facets") or []:
            for item in facet.get("values") or []:
                name = item.get("name") if isinstance(item, dict) else None
                if name and name not in names:
                    names.append(name)
        return names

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
                return response.json()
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
        url = f"{COOP_RECIPE_API_BASE_URL}/recipes/{recipe_id}?api-version={COOP_RECIPE_API_VERSION}"
        response = self._client.get(
            url,
            headers={
                "Accept": "application/json",
                "Ocp-Apim-Subscription-Key": self._api_key,
            },
        )
        response.raise_for_status()
        return response.json()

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
        url = f"{COOP_RECIPE_API_BASE_URL}/recipes?recipeIds={ids_param}&api-version={COOP_RECIPE_API_VERSION}"
        response = self._client.get(
            url,
            headers={
                "Accept": "application/json",
                "Ocp-Apim-Subscription-Key": self._api_key,
            },
        )
        response.raise_for_status()
        return response.json()
