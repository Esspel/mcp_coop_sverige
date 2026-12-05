"""MCP server exposing Coop recipe tools."""

from __future__ import annotations

import logging
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from mcp.server.mcpserver import MCPServer

from . import service
from .config import MAX_LIMIT, MIN_LIMIT

logger = logging.getLogger("coop_mcp")


def create_server() -> MCPServer:
    """Factory function to create a fresh MCP server instance.

    This is useful for testing, to avoid shared state between tests.
    """
    return mcp


# Create MCP server instance
mcp = MCPServer(
    name="Coop Recept",
    instructions=(
        "Coop Sverige recipe tools. "
        "Use these tools to search recipes, get full recipe details, "
        "scale ingredients, and compare multiple recipes."
    ),
)


# Custom health check route for MCP endpoint
@mcp.custom_route("/healthz", methods=["GET"])
async def health_check(request: Request) -> Any:
    """Health check endpoint for the MCP server."""
    return JSONResponse({"status": "ok"})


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
@mcp.tool("get_recipe", title="Hämta recept", description="Get detailed recipe information from a Coop recipe page. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.")
def _get_recipe(recipe_id: int | str | None = None, url: str | None = None) -> dict[str, Any]:
    """Get detailed recipe information by recipe ID or URL.

    Args:
        recipe_id: Recipe ID from search_recipes results. This is the same
                     value as externalId in the Coop detail API.
        url: URL of the Coop recipe page, i.e. the 'url' field from
             search_recipes results. Optional if recipe_id is provided.

    Returns:
        dict with recipe details including ingredients, instructions,
        cooking time, servings, and nutritional information.
    """
    return service.get_recipe(url=url, recipe_id=recipe_id)


# Tool 3: Get recipe ingredients
@mcp.tool("get_recipe_ingredients", title="Hämta receptingredienser", description="Get structured ingredients for a recipe with parsed quantities, units, and optional scaling. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.")
def _get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
    target_servings: int | None = None,
) -> dict[str, Any]:
    """Get structured ingredients for a recipe with optional scaling.

    Args:
        recipe_id: Recipe ID from search_recipes results.
        url: URL of the Coop recipe page. Optional if recipe_id is provided.
        target_servings: Scale ingredients to this number of servings.

    Returns:
        dict with recipe name, original servings, ingredient groups,
        and structured ingredients with original/scaled quantities.
    """
    return service.get_recipe_ingredients(
        recipe_id=recipe_id,
        url=url,
        target_servings=target_servings,
    )


# Tool 4: Scale recipe ingredients
@mcp.tool("scale_recipe", title="Skalera recept", description="Scale a recipe's ingredients to a target number of servings. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.")
def _scale_recipe(servings: int, url: str | None = None, recipe_id: int | str | None = None) -> dict[str, Any]:
    """Scale recipe ingredients based on desired servings.

    Args:
        servings: New number of servings (positive integer).
        url: URL of the Coop recipe page, i.e. the 'url' field from
             search_recipes results. Optional if recipe_id is provided.
        recipe_id: Recipe ID from search_recipes results. This is the same
                     value as externalId in the Coop detail API.

    Returns:
        dict with scaled ingredients and measurements.
    """
    return service.scale_recipe(url=url, servings=servings, recipe_id=recipe_id)


# Tool 4: Get recipe categories
@mcp.tool("get_recipe_categories", title="Hämta receptkategorier", description="Get all available recipe categories from Coop Sverige.")
def _get_recipe_categories() -> dict[str, Any]:
    """Get all available recipe categories from Coop API facets."""
    return service.get_recipe_categories()


# Tool 5: Get recipe filters
@mcp.tool("get_recipe_filters", title="Hämta receptfilter", description="Get available filter values and metadata from Coop API facets (categories, meal types, difficulties, special diets, ingredients, etc.).")
def _get_recipe_filters() -> dict[str, Any]:
    """Get available filter values and metadata from Coop API facets."""
    return service.get_recipe_filters()


# Tool 6: Compare recipes
@mcp.tool("compare_recipes", title="Jämför recept", description="Compare multiple recipes to find similarities and differences. Pass the recipes' 'id' fields from search_recipes results (max 5).")
def _compare_recipes(recipe_ids: list[int | str] | None = None, urls: list[str] | None = None) -> dict[str, Any]:
    """Compare multiple recipes.

    Args:
        recipe_ids: List of recipe IDs from search_recipes results (max 5).
                    This is the preferred method as it uses the detail API.
        urls: Alternative list of Coop recipe page URLs from search results (max 5).

    Returns:
        dict with comparison results including ingredient differences
        and similarity scores.
    """
    if recipe_ids:
        if len(recipe_ids) > 5:
            raise ValueError("Maximum 5 recipes to compare")
    if urls and len(urls) > 5:
        raise ValueError("Maximum 5 recipes to compare")
    return service.compare_recipes(urls=urls or [], external_ids=recipe_ids)