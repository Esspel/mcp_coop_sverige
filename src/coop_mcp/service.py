"""Service layer: business logic for the MCP tools."""

from __future__ import annotations

import time
from typing import Any

from . import scaling as scaling_mod
from .config import COOP_WEBSITE_BASE_URL
from .coop_api import CoopAPIClient
from .ingredient_parser import ParsedIngredient, parse_ingredients, scale_ingredients as scale_parsed_ingredients, ingredient_to_dict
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
    available = client.get_all_categories()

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
        "filter_metadata": data.get("_meta", {}),
    }


def get_recipe_categories() -> dict[str, Any]:
    """Get all available recipe categories from Coop API facets."""
    client = get_client()
    categories = client.get_all_categories()
    return {"categories": categories}


def get_recipe_filters() -> dict[str, Any]:
    """Get available filter values and metadata from Coop API facets."""
    client = get_client()
    filter_metadata = client.get_filter_metadata()
    return {"filters": filter_metadata}


def get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
    target_servings: int | None = None,
) -> dict[str, Any]:
    """Get structured ingredients for a recipe, with optional scaling.

    Args:
        recipe_id: Recipe ID from Coop API (search result id or externalId)
        url: Full URL to a Coop recipe page (alternative to recipe_id)
        target_servings: Scale ingredients to this number of servings

    Returns:
        Recipe name, original servings, ingredient groups, and structured ingredients
        with original and optionally scaled quantities.
    """
    # Get full recipe data first
    recipe = get_recipe(url=url, recipe_id=recipe_id)

    # Extract ingredients from recipe
    raw_ingredients = recipe.get("ingredients", [])
    ingredient_groups = recipe.get("ingredient_groups", [])
    original_servings = recipe.get("servings")

    # Parse ingredients using the robust Swedish parser
    parsed_ingredients = parse_ingredients(raw_ingredients)

    # Scale if target servings provided and we have original servings
    scaled_ingredients = None
    if target_servings is not None and original_servings is not None and original_servings > 0:
        scaled_ingredients = scale_parsed_ingredients(parsed_ingredients, original_servings, target_servings)

    # Build result
    result = {
        "recipe_name": recipe.get("name"),
        "original_servings": original_servings,
        "target_servings": target_servings,
        "ingredient_groups": ingredient_groups,
        "ingredients": [
            ingredient_to_dict(parsed, scaled)
            for parsed, scaled in zip(parsed_ingredients, scaled_ingredients or [])
        ],
        "scaled": scaled_ingredients is not None,
    }

    return result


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
            # Preserve structured object with all fields for the parser
            all_ingredients.append({
                "name": ing.get("name"),
                "quantity": ing.get("quantity", ""),
                "unit": ing.get("unit", ""),
                "prefix": ing.get("prefix", ""),
            })

    # Extract cooking instructions (may be HTML from coop.se)
    raw_instructions = detail.get("cookingInstructions") or ""
    if isinstance(raw_instructions, str):
        import re
        # First, replace <p> tags with newlines to preserve step separation
        raw_instructions = re.sub(r"</?p>", "\n", raw_instructions)
        # Remove other HTML tags
        raw_instructions = re.sub(r"<[^>]+>", "", raw_instructions)

    # Split into steps (rough heuristic: split on newlines or numbered lists)
    steps = [s.strip() for s in re.split(r"[\n]+", raw_instructions) if s.strip() and s.strip() != "<p>"]
    if not steps:
        steps = [raw_instructions] if raw_instructions else []

    # Use yield_value as fallback for servings
    servings = detail.get("numberOfServings") or detail.get("yieldValue") or 4

    return {
        "id": detail.get("id") or int(detail.get("externalId")),
        "name": detail.get("name"),
        "description": detail.get("preamble") or detail.get("alternativeTitle"),
        "url": detail.get("url"),
        "image": detail.get("imageUrl"),
        "rating": detail.get("avgRating"),
        "servings": servings,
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
        # Preserve ingredient groups from the detail API
        "ingredient_groups": [{"name": part.get("name", ""), "ingredients": part.get("ingredients", [])} for part in parts],
    }


def scale_recipe(url: str | None = None, servings: int | None = None, recipe_id: int | str | None = None) -> dict[str, Any]:
    """Scale a recipe's ingredients to a target number of servings.

    Args:
        url: URL of the Coop recipe page (from search results). Can be None if recipe_id is provided.
        servings: Target number of servings (positive integer).
        recipe_id: Optional recipe ID (externalId) for direct lookup via
                   Coop's detail API, bypassing HTML parsing.

    Returns:
        Dict with 'original_servings', 'target_servings', 'recipe_name',
        'ingredient_groups', 'instructions', and 'scaled_ingredients'.
        Instructions are NOT modified - only ingredient quantities are scaled.
    """
    if servings is None or servings <= 0:
        raise ValueError("servings must be a positive integer")

    if recipe_id is None:
        raise ValueError("Either url or recipe_id must be provided")

    # Get full recipe with structured ingredients (using the same data from API)
    recipe = get_recipe(recipe_id=recipe_id)

    original_servings = recipe.get("servings", 4) or 4
    raw_ingredients = recipe.get("ingredients", [])
    ingredient_groups = recipe.get("ingredient_groups", [])
    instructions = recipe.get("instructions", [])

    # Parse ingredients using the robust Swedish parser
    parsed_ingredients = parse_ingredients(raw_ingredients)

    # Scale ingredients - only numeric quantities are scaled
    scaled_ingredients = scale_parsed_ingredients(parsed_ingredients, original_servings, servings)

    # Build result with structured output - return both original and scaled
    return {
        "original_servings": original_servings,
        "target_servings": servings,
        "recipe_name": recipe.get("name"),
        "ingredient_groups": ingredient_groups,
        "instructions": instructions,  # Instructions are NOT modified
        "scaled_ingredients": [
            ingredient_to_dict(parsed, scaled)
            for parsed, scaled in zip(parsed_ingredients, scaled_ingredients)
        ],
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