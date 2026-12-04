"""Service layer: business logic for the MCP tools."""

from __future__ import annotations

import re
from typing import Any

from . import jsonld_parser as jsonld_mod
from . import scaling as scaling_mod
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
    data = client.search(query=query, ingredients=ingredients, category=category)
    results = data.get("results") or {}
    items = results.get("items") or []
    total = results.get("count")
    available = client.categories()

    # Apply limit
    limited = items[:limit]

    return {
        "total": total,
        "returned": len(limited),
        "items": [
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "description": item.get("description") or item.get("alternative_title"),
                "url": item.get("url"),
                "image": item.get("image_url"),
                "rating": item.get("average_rating"),
                "cooking_time": item.get("cooking_time"),
                "servings": item.get("yield_value"),
                "categories": item.get("categories"),
            }
            for item in limited
        ],
        "categories": available,
    }


def get_recipe(url: str | None = None, recipe_id: str | None = None) -> dict[str, Any]:
    """Get a full recipe by verified URL or recipe ID.

    Args:
        url: Full URL to a Coop recipe page.
        recipe_id: Recipe ID to search for.

    Returns:
        Normalized recipe data.
    """
    if url is not None:
        if not is_allowed_coop_url(url):
            raise ValueError(f"URL not allowed: {url}")
        return _recipe_from_url(url)

    if recipe_id is not None:
        return _recipe_from_id(recipe_id)

    raise ValueError("Either url or recipe_id must be provided")


def _recipe_from_id(recipe_id: str) -> dict[str, Any]:
    """Get a recipe by searching for the ID."""
    recipes = search_recipes(query=recipe_id, ingredients=None, category=None, limit=None)
    for item in recipes["items"]:
        if item["id"] == recipe_id:
            return _recipe_from_url(item["url"])
    raise ValueError(f"Recipe {recipe_id} not found")


def _recipe_from_url(url: str) -> dict[str, Any]:
    """Fetch and parse recipe from URL."""
    if not is_allowed_coop_url(url):
        raise ValueError(f"URL not allowed: {url}")
    html = jsonld_mod.fetch_recipe_page(url)
    recipes = jsonld_mod.parse_recipe_json_ld(html)
    if not recipes:
        raise ValueError(f"No Recipe JSON-LD found at {url}")
    recipe = recipes[0]
    recipe["url"] = url  # Add URL to recipe
    return recipe


def get_recipe_categories() -> list[str]:
    return get_client().categories()


def scale_recipe(
    recipe_id: str | None = None,
    url: str | None = None,
    servings: int = 1,
) -> dict[str, Any]:
    """Scale a recipe ingredients to a target number of servings.

    Args:
        recipe_id: Recipe ID (searches for the recipe).
        url: Direct URL to a Coop recipe page.
        servings: Target number of portions.

    Returns:
        Dict with original_servings, target_servings, and scaled ingredients.
    """
    if servings <= 0:
        raise ValueError("servings must be a positive integer")

    # Get recipe by ID or URL
    recipe = get_recipe(url=url, recipe_id=recipe_id)
    ingredients = recipe.get("ingredients", [])
    original_servings = recipe.get("servings")
    scaled = scaling_mod.scale_ingredients(ingredients, original_servings, servings)
    return {
        "original_servings": original_servings,
        "target_servings": servings,
        "ingredients": scaled,
    }


def compare_recipes(recipe_ids: list[str]) -> dict[str, Any]:
    """Compare multiple recipes side by side.

    Extracts comparable information from each recipe.
    """
    recipes_data: list[dict[str, Any]] = []

    for recipe_id in recipe_ids:
        try:
            recipe = get_recipe(recipe_id=recipe_id)

            comparable = {
                "id": recipe_id,
                "name": recipe.get("name"),
                "description": recipe.get("description"),
                "image": recipe.get("image"),
                "cooking_time": recipe.get("cook_time_minutes") or recipe.get("cookTime"),
                "preparation_time": recipe.get("prep_time_minutes") or recipe.get("prepTime"),
                "total_time": recipe.get("total_time_minutes")
                or recipe.get("totalTime"),
                "servings": recipe.get("servings"),
                "difficulty": recipe.get("difficulty"),
                "rating": recipe.get("averageRating") if "averageRating" in recipe else None,
                "review_count": recipe.get("reviewCount") if "reviewCount" in recipe else None,
                "categories": recipe.get("categories") or recipe.get("category"),
                "url": recipe.get("url"),
            }

            ingredients = recipe.get("ingredients", [])
            parsed_ingredients: list[dict[str, Any]] = []
            for ing in ingredients:
                qty, unit = scaling_mod.parse_quantity(ing)
                if qty is not None:
                    # Extract ingredient name by removing quantity
                    match = re.match(r"^\s*[0-9]+(?:\s+[0-9]+/[0-9]+)?|[0-9]+/[0-9]+|[0-9]+(?:[.,][0-9]+)?\s*(.*)$", ing)
                    name = match.group(1).strip() if match and match.group(1) else ing
                    parsed_ingredients.append({
                        "name": name,
                        "quantity": qty,
                        "unit": unit,
                        "original": ing,
                        "scalable": True,
                    })
                else:
                    parsed_ingredients.append({
                        "name": ing,
                        "quantity": None,
                        "unit": None,
                        "original": ing,
                        "scalable": False,
                    })
            comparable["ingredients"] = parsed_ingredients

            if "nutrition" in recipe:
                comparable["nutrition"] = recipe["nutrition"]

            recipes_data.append(comparable)

        except Exception as e:
            recipes_data.append({
                "id": recipe_id,
                "error": str(e),
            })

    return {"recipes": recipes_data}