"""MCP server exposing Coop recipe tools."""

from __future__ import annotations

import logging
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import service
from .config import MAX_CATEGORIES, MAX_LIMIT, MAX_QUERY_LENGTH, MIN_LIMIT

logger = logging.getLogger("coop_mcp")

# Create MCP server instance
mcp = MCPServer(
    name="Coop Recept",
    instructions=(
        "Coop Sverige recipe tools. "
        "Use these tools to search recipes, get full recipe details, "
        "scale ingredients, and compare multiple recipes."
    ),
)


# Tool 1: Search recipes
def _search_recipes(
    query: str | None = None,
    ingredients: list[str] | None = None,
    category: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Search Coop recipes by query, ingredients, and/or category.

    Returns structured search results with recipe IDs, names, descriptions,
    images, ratings, cooking times, servings, and URLs.

    Args:
        query: Free text search term (e.g., "pannkakor").
        ingredients: List of ingredient names to filter by (e.g., ["ägg", "mjöl"]).
        category: Recipe category name (e.g., "Pannkakor", "Middag").
        limit: Maximum number of results to return (default: 10, max: 50).

    Returns:
        dict with 'total', 'returned', 'items' (list of recipe summaries),
        and 'categories' (available categories).
    """
    # Validate limit
    if limit < MIN_LIMIT:
        limit = MIN_LIMIT
    elif limit > MAX_LIMIT:
        limit = MAX_LIMIT

    return service.search_recipes(query=query, ingredients=ingredients, category=category, limit=limit)


mcp.add_tool(
    fn=_search_recipes,
    name="search_recipes",
    title="Sök recept",
    description=(
        "Search Coop recipes by query, ingredients, and/or category. "
        "Returns structured search results with recipe IDs, names, descriptions, "
        "images, ratings, cooking times, servings, and URLs."
    ),
)


# Tool 2: Get recipe
def _get_recipe(url: str) -> dict[str, Any]:
    """Get a complete recipe from a Coop recipe URL.

    Returns full recipe details including ingredients with quantities,
    cooking instructions, preparation times, difficulty, ratings, and images.

    Args:
        url: Full URL to a Coop recipe page (e.g., "https://www.coop.se/recept/...").

    Returns:
        dict with normalized recipe data including:
        - name, servings, ingredients (list of strings)
        - instructions (list of steps)
        - total_time_minutes, prep_time_minutes, cook_time_minutes
        - difficulty, description, image
        - nutrition, author, publisher, category
    """
    return service.get_recipe(url=url)


mcp.add_tool(
    fn=_get_recipe,
    name="get_recipe",
    title="Hämta recept",
    description=(
        "Get a complete recipe from a Coop recipe URL. "
        "Returns full recipe details including ingredients, instructions, "
        "preparation times, difficulty, ratings, and images."
    ),
)


# Tool 3: Get recipe categories
def _get_recipe_categories() -> dict[str, Any]:
    """List all available recipe categories from Coop.

    Returns:
        dict with 'categories' key containing a list of category names.
    """
    return {"categories": service.get_recipe_categories()}


mcp.add_tool(
    fn=_get_recipe_categories,
    name="get_recipe_categories",
    title="Hämta receptkategorier",
    description="List all available recipe categories from Coop.",
)


# Tool 4: Scale recipe
def _scale_recipe(
    url: str,
    target_servings: int,
) -> dict[str, Any]:
    """Scale a recipe's ingredients to a target number of servings.

    Returns original and scaled ingredient quantities.

    Args:
        url: Full URL to a Coop recipe page.
        target_servings: Desired number of portions (must be positive integer).

    Returns:
        dict with 'original_servings', 'target_servings', and 'ingredients'
        (list of dicts with 'original', 'scaled', and 'scalable' keys).
    """
    if target_servings <= 0:
        raise ValueError("target_servings must be a positive integer")

    return service.scale_recipe(url=url, servings=target_servings)


mcp.add_tool(
    fn=_scale_recipe,
    name="scale_recipe",
    title="Skala recept",
    description=(
        "Scale a recipe's ingredients to a target number of servings. "
        "Returns original and scaled ingredient quantities."
    ),
)


# Tool 5: Compare recipes
def _compare_recipes(recipe_ids: list[str]) -> dict[str, Any]:
    """Compare multiple recipes side by side.

    Extracts comparable information like cooking time, servings,
    ingredients, ratings for each recipe.

    Args:
        recipe_ids: List of recipe IDs to compare (from search results).

    Returns:
        dict with 'recipes' key containing list of comparable recipe data for each ID.
        Each recipe includes: id, name, description, image, cooking_time,
        preparation_time, total_time, servings, difficulty, rating,
        review_count, categories, ingredients, nutrition.
    """
    return service.compare_recipes(recipe_ids=recipe_ids)


mcp.add_tool(
    fn=_compare_recipes,
    name="compare_recipes",
    title="Jämför recept",
    description=(
        "Compare multiple recipes side by side. "
        "Returns comparable information like cooking time, servings, ingredients, ratings for each recipe."
    ),
)


def create_server() -> MCPServer:
    """Return the configured MCP server instance."""
    return mcp


def get_app():
    """Get the Starlette app for the MCP server."""
    return mcp.streamable_http_app()