"""Service layer: business logic for the MCP tools."""

from __future__ import annotations

import time
from typing import Any

from . import scaling as scaling_mod
from .config import COOP_WEBSITE_BASE_URL
from .coop_api import CoopAPIClient
from .security import is_allowed_coop_url

_client: CoopAPIClient | None = None


def set_client(client: CoopAPIClient) -> None:
    global _client
    _client = client


def get_client() -> CoopAPIClient:
    if _client is None:
        raise RuntimeError("Coop API client not configured")
    return _client


def search_recipes(
    query: str | None,
    ingredients: list[str] | None,
    category: str | None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Search recipes and return a bounded, structured result."""
    from .config import MAX_CATEGORIES, MAX_LIMIT, MIN_LIMIT

    # Validate inputs
    if limit is not None:
        if limit < MIN_LIMIT:
            limit = MIN_LIMIT
        elif limit > MAX_LIMIT:
            limit = MAX_LIMIT
    else:
        limit = 10  # Default

    client = get_client()
    data = client.search(query=query, ingredients=ingredients, category=category, limit=limit)
    results = data.get("results") or {}
    items = results.get("items") or []
    total = results.get("count")
    available = client.categories()

    # Return items with URL normalized to absolute URL (search API returns relative paths)
    return {
        "total": total,
        "returned": len(items),
        "items": [
            {
                "id": item.get("id"),                            # search result id (int)
                "external_id": item.get("externalId"),           # Coop recipe id (int)
                "name": item.get("name"),
                "description": item.get("preamble") or item.get("description") or item.get("alternative_title"),
                "url": _full_url(item.get("url")),
                "image": item.get("image_url"),
                "rating": item.get("average_rating"),
                "cooking_time": item.get("cooking_time"),
                "servings": item.get("yield_value"),
                "categories": item.get("categories"),
            }
            for item in items
        ],
        "categories": available,
    }


def _full_url(url: str | None) -> str | None:
    """Turn a relative API url (e.g. '/recept/foo/') into an absolute one."""
    if url and url.startswith("/"):
        return COOP_WEBSITE_BASE_URL + url
    return url


def get_recipe(url: str | None = None, recipe_id: int | str | None = None) -> dict[str, Any]:
    """Get a full recipe by verified URL or recipe ID.

    Args:
        url: Full URL to a Coop recipe page (or relative path from search).
        recipe_id: Recipe ID to fetch from detail API.

    Returns:
        Normalized recipe data with ingredients, instructions, nutrition, etc.
    """
    if url is not None:
        url = _full_url(url)
        if not is_allowed_coop_url(url):
            raise ValueError(f"URL not allowed: {url}")
        return _recipe_from_url(url)

    if recipe_id is not None:
        return _recipe_from_detail_api(int(recipe_id))

    raise ValueError("Either url or recipe_id must be provided")


def _recipe_from_url(url: str) -> dict[str, Any]:
    """Fallback: fetch a recipe page and parse JSON-LD.

    Note: Coop no longer embeds JSON-LD in recipe pages, so this returns
    a minimal response with just the URL. Use recipe_id for full data.
    """
    client = get_client()
    # Extract id from the URL path if possible
    # URL format: https://www.coop.se/recept/<slug>/
    # Fall back to minimal response with the URL
    from .jsonld_parser import fetch_recipe_page, extract_recipe_data

    try:
        html = fetch_recipe_page(url, client._client)
        return extract_recipe_data(html, url)
    except Exception:
        # Return minimal structure if page fetch fails
        return {
            "url": url,
            "name": "Unknown Recipe",
            "id": None,
            "ingredients": [],
            "instructions": [],
        }


def _recipe_from_detail_api(recipe_id: int) -> dict[str, Any]:
    """Fetch recipe via Coop's dedicated detail endpoint."""
    client = get_client()
    detail = client.get_recipe_by_id(recipe_id)

    # Extract the first part's ingredients (all parts combined have same structure)
    parts = detail.get("recipePart") or []
    all_ingredients = []
    for part in parts:
        for ing in part.get("ingredients") or []:
            # Normalize ingredient to flat dict
            all_ingredients.append({
                "name": ing.get("name"),
                "quantity": ing.get("quantity", ""),
                "unit": ing.get("unit", ""),
            })

    # Extract cooking instructions (may be HTML from coop.se)
    raw_instructions = detail.get("cookingInstructions") or ""
    if isinstance(raw_instructions, str):
        import re
        raw_instructions = re.sub(r"<[^>]+>", "", raw_instructions)

    # Split into steps (rough heuristic: split on <p> or numbered lists)
    steps = [s.strip() for s in re.split(r"[\n]+", raw_instructions) if s.strip() and s.strip() != "<p>"]
    if not steps:
        steps = [raw_instructions] if raw_instructions else []

    return {
        "id": detail.get("id") or int(detail.get("externalId")),
        "name": detail.get("name"),
        "description": detail.get("preamble") or detail.get("alternativeTitle"),
        "url": detail.get("url"),
        "image": detail.get("imageUrl"),
        "rating": detail.get("avgRating"),
        "servings": detail.get("numberOfServings"),
        "categories": detail.get("categories", []),
        "ingredients": all_ingredients,
        "instructions": steps,
        "prep_time": detail.get("preparationTime"),
        "cook_time": detail.get("cookingTime"),
        "total_time": detail.get("totalTime"),
        "oven_temp": detail.get("ovenTemperature"),
        "yield_value": detail.get("yieldValue"),
        "yield_unit": detail.get("yieldUnit"),
        "protein_gram": detail.get("proteinGram"),
        "carb_gram": detail.get("carbGram"),
        "fat_gram": detail.get("fatGram"),
    }


def scale_recipe(url: str | None = None, servings: int | None = None, recipe_id: int | str | None = None) -> dict[str, Any]:
    """Scale a recipe's ingredients to a target number of servings.

    Args:
        url: URL of the Coop recipe page (from search results). Can be None if recipe_id is provided.
        servings: Target number of servings (positive integer).
        recipe_id: Optional recipe ID (externalId) for direct lookup via
                   Coop's detail API, bypassing HTML parsing.

    Returns:
        Dict with 'original_servings', 'target_servings', and 'scaled_ingredients'.
    """
    if servings <= 0:
        raise ValueError("servings must be a positive integer")

    if recipe_id is None:
        raise ValueError("Either url or recipe_id must be provided")

    recipe = _recipe_from_detail_api(int(recipe_id))

    original_servings = recipe.get("servings", 4) or 4

    scale_factor = servings / original_servings

    scaled_ingredients = []
    for ing in recipe.get("ingredients") or []:
        qty = ing.get("quantity")
        if qty:
            try:
                # Handle decimal quantities
                base = float(str(qty).replace(",", "."))
                new_qty = base * scale_factor
                if new_qty == int(new_qty):
                    new_qty = str(int(new_qty))
                else:
                    new_qty = str(round(new_qty, 1))
            except (ValueError, TypeError):
                new_qty = str(qty)
        else:
            new_qty = str(qty) if qty else ""

        scaled_ingredients.append({
            "name": ing.get("name"),
            "quantity": new_qty,
            "unit": ing.get("unit"),
        })

    return {
        "name": recipe.get("name"),
        "url": recipe.get("url"),
        "original_servings": original_servings,
        "target_servings": servings,
        "scaled_ingredients": scaled_ingredients,
    }


def compare_recipes(urls: list[str], external_ids: list[int | str] | None = None) -> dict[str, Any]:
    """Compare multiple recipes side by side.

    Extracts comparable information from each recipe.

    Args:
        urls: List of Coop recipe page URLs (from search results).
        external_ids: Alternative list of recipe external IDs to fetch directly
                     via Coop's detail API. This is more efficient.

    Returns:
        Dict with 'recipes' list containing name, ingredients, and differences.
    """
    recipes_data: list[dict[str, Any]] = []

    # Fetch by ids if we have them
    if external_ids:
        client = get_client()
        # Fetch each recipe individually (batch endpoint doesn't support comma-separated IDs)
        for ext_id in external_ids:
            try:
                detail = client.get_recipe_by_id(int(ext_id))
                if isinstance(detail, dict):
                    recipes_data.append(_parse_detail_recipe(detail))
            except Exception as e:
                recipes_data.append({
                    "id": ext_id,
                    "name": f"Error loading recipe {ext_id}",
                    "error": str(e),
                })

    # If we only have URLs, we'd need to fetch each one (less efficient)
    # For now, require external_ids for efficiency
    if not external_ids and urls:
        for url in urls:
            # Note: this will use HTML parsing fallback, which is slow
            rec = get_recipe(url=url)
            recipes_data.append(rec)

    # Build comparison view
    result_recipes = []
    for rec in recipes_data:
        # Get ingredient names for comparison
        ingredient_names = sorted({i.get("name") for i in rec.get("ingredients") or []})
        result_recipes.append({
            "id": rec.get("id"),
            "name": rec.get("name"),
            "ingredients_count": len(ingredient_names),
            "servings": rec.get("servings"),
            "cooking_time": rec.get("cook_time"),
            "error": None,
        })

    return {
        "recipes": result_recipes,
        "total": len(result_recipes),
    }


def _parse_detail_recipe(detail: dict[str, Any]) -> dict[str, Any]:
    """Parse a Coop recipe detail response into normalized form."""
    parts = detail.get("recipePart") or []
    all_ingredients = []
    for part in parts:
        for ing in part.get("ingredients") or []:
            all_ingredients.append({
                "name": ing.get("name"),
                "quantity": ing.get("quantity", ""),
                "unit": ing.get("unit", ""),
            })

    return {
        "id": detail.get("id") or int(detail.get("externalId")),
        "name": detail.get("name"),
        "description": detail.get("preamble") or detail.get("alternativeTitle"),
        "url": detail.get("url"),
        "image": detail.get("imageUrl"),
        "rating": detail.get("avgRating"),
        "servings": detail.get("numberOfServings"),
        "categories": detail.get("categories", []),
        "ingredients": all_ingredients,
    }