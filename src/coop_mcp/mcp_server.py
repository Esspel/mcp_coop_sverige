"""MCP server exposing Coop recipe tools."""

from __future__ import annotations

import logging
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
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
@mcp.tool("get_recipe", title="Hämta recept", description="Get detailed recipe information. Returns full recipe details including ingredients, instructions, and serving information.")
def _get_recipe(recipe_id: str) -> dict[str, Any]:
    """Get detailed recipe information by ID.

    Args:
        recipe_id: The unique identifier of the recipe.
        Returns full recipe details including ingredients and instructions.

    Returns:
        dict with recipe details including ingredients, instructions,
        cooking time, servings, and nutritional information.
    """
    return service.get_recipe(recipe_id)


# Tool 3: Scale recipe ingredients
@mcp.tool("scale_recipe", title="Skalera recept", description="Scale recipe ingredients up or down based on desired number of servings.")
def _scale_recipe(recipe_id: str, servings: int) -> dict[str, Any]:
    """Scale recipe ingredients based on desired servings.

    Args:
        recipe_id: The unique identifier of the recipe.
        servings: New number of servings (positive integer).

    Returns:
        dict with scaled ingredients and measurements.
    """
    return service.scale_recipe(recipe_id, servings)


# Tool 4: Compare recipes
@mcp.tool("compare_recipes", title="Jämför recept", description="Compare multiple recipes to find similarities and differences.")
def _compare_recipes(recipe_ids: list[str]) -> dict[str, Any]:
    """Compare multiple recipes.

    Args:
        recipe_ids: List of recipe IDs to compare (max 5).

    Returns:
        dict with comparison results including ingredient differences
        and similarity scores.
    """
    if len(recipe_ids) > MAX_CATEGORIES:
        raise ValueError(f"Maximum {MAX_CATEGORIES} recipes to compare")
    return service.compare_recipes(recipe_ids)


def get_app(streamable_http_path: str = "/mcp", custom_starlette_routes: list[Route] | None = None) -> Any:
    """Get the Starlette app for the MCP server.

    Args:
        streamable_http_path: Path for the streamable HTTP MCP endpoint.
        custom_starlette_routes: Additional routes to add to the app.

    Returns:
        Starlette app configured for MCP Streamable HTTP.
    """
    return mcp.streamable_http_app(
        streamable_http_path=streamable_http_path,
        custom_starlette_routes=custom_starlette_routes or [],
    )