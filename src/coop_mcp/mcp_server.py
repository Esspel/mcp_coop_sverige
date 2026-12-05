"""MCP server exposing Coop recipe tools with MCP Apps UI integration."""

from __future__ import annotations

import logging
from typing import Any

import json
from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse, HTMLResponse
from starlette.routing import Route
from mcp.server.mcpserver import MCPServer

from . import service
from .coop_api import CoopAPIError
from .config import MAX_LIMIT, MIN_LIMIT

# MCP Apps UI constants
RESOURCE_MIME_TYPE = "text/html+skybridge"
SEARCH_RESULTS_URI = "ui://widget/search-results"
RECIPE_DETAIL_URI = "ui://widget/recipe-detail"
RECIPE_COMPARISON_URI = "ui://widget/recipe-comparison"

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


# UI Resource routes for MCP Apps (serves the React app built with @openai/apps-sdk-ui)
# These endpoints serve the pre-built widget HTML files
import os
from pathlib import Path

_UI_DIST_DIR = Path(__file__).parent / "ui" / "dist"

def _serve_widget(widget_name: str) -> HTMLResponse:
    """Serve a widget HTML file from the built UI dist directory."""
    widget_path = _UI_DIST_DIR / f"{widget_name}.html"
    if widget_path.exists():
        with open(widget_path, "r", encoding="utf-8") as f:
            content = f.read()
        return HTMLResponse(content, media_type=RESOURCE_MIME_TYPE)
    # Fallback for development - serve index.html with widget param
    index_path = _UI_DIST_DIR / "index.html"
    if index_path.exists():
        with open(index_path, "r", encoding="utf-8") as f:
            content = f.read()
        # Inject widget parameter
        content = content.replace(
            '<div id="root"></div>',
            f'<div id="root" data-widget="{widget_name}"></div>'
        )
        return HTMLResponse(content, media_type=RESOURCE_MIME_TYPE)
    return HTMLResponse("<html><body>Widget not built. Run 'npm run build' in src/coop_mcp/ui</body></html>", media_type="text/html")


@mcp.custom_route("/ui/search-results", methods=["GET"])
async def ui_search_results(request: Request) -> Any:
    """Serve the search results widget."""
    return _serve_widget("search-results")


@mcp.custom_route("/ui/recipe-detail", methods=["GET"])
async def ui_recipe_detail(request: Request) -> Any:
    """Serve the recipe detail widget."""
    return _serve_widget("recipe-detail")


@mcp.custom_route("/ui/recipe-comparison", methods=["GET"])
async def ui_recipe_comparison(request: Request) -> Any:
    """Serve the recipe comparison widget."""
    return _serve_widget("recipe-comparison")


@mcp.custom_route("/ui/assets/{file_path:path}", methods=["GET"])
async def ui_assets(request: Request) -> Any:
    """Serve static assets (fonts, images, etc.)."""
    from starlette.responses import FileResponse
    file_path = request.path_params["file_path"]
    asset_path = Path(__file__).parent / "ui" / "assets" / file_path
    if asset_path.exists():
        return FileResponse(asset_path)
    return JSONResponse({"error": "Asset not found"}, status_code=404)


# MCP Apps resource registration endpoints
@mcp.custom_route("/ui/resources", methods=["GET"])
async def ui_resources(request: Request) -> Any:
    """List all available UI resources for MCP Apps."""
    base_url = str(request.base_url).rstrip('/')
    return JSONResponse({
        "resources": [
            {"uri": "ui://widget/search-results", "mimeType": RESOURCE_MIME_TYPE, "name": "Sökresultat", "url": f"{base_url}/ui/search-results"},
            {"uri": "ui://widget/recipe-detail", "mimeType": RESOURCE_MIME_TYPE, "name": "Receptdetaljer", "url": f"{base_url}/ui/recipe-detail"},
            {"uri": "ui://widget/recipe-comparison", "mimeType": RESOURCE_MIME_TYPE, "name": "Receptjämförelse", "url": f"{base_url}/ui/recipe-comparison"},
        ]
    })


# Tool 1: Search recipes
@mcp.tool(
    "search_recipes",
    title="Sök recept",
    description="Search Coop recipes by query, ingredients, category, meal type, difficulty, max time, rating, special diet.",
    meta={"ui": {"resourceUri": SEARCH_RESULTS_URI}},
)
def _search_recipes(
    query: str | None = None,
    ingredients: list[str] | None = None,
    category: str | None = None,
    meal_type: str | None = None,
    difficulty: str | None = None,
    max_time_minutes: int | None = None,
    min_rating: float | None = None,
    special_diet: list[str] | None = None,
    limit: int = 10,
    sort_by: str | None = None,
) -> dict[str, Any]:
    """Search Coop recipes by query, ingredients, and/or category.

    Returns structured search results with recipe IDs, names, descriptions,
    images, ratings, cooking times, servings, and URLs.

    Args:
        query: Free text search term (e.g., "pannkakor").
        ingredients: List of ingredient names to filter by (e.g., ["ägg", "mjöl"]).
        category: Recipe category name (e.g., "Pannkakor", "Middag").
        meal_type: Meal type (e.g., "Middag", "Frukost", "Brunch", "Efterrätt").
        difficulty: Difficulty level ("Enkel", "Snabb").
        max_time_minutes: Maximum cooking time in minutes.
        min_rating: Minimum average rating (0-5).
        special_diet: Special diets (e.g., "Vegetariskt", "Veganskt", "Glutenfritt").
        limit: Maximum number of results to return (default: 10, max: 50).
        sort_by: Sort order (not supported by API, noted in metadata).

    Returns:
        dict with 'total', 'returned', 'items' (list of recipe summaries),
        and 'categories' (available categories).
    """
    # Validate inputs
    if query is not None and len(query) > 200:
        return {"error": "Query too long (max 200 characters)"}
    if limit < MIN_LIMIT:
        limit = MIN_LIMIT
    elif limit > MAX_LIMIT:
        limit = MAX_LIMIT
    if min_rating is not None and (min_rating < 0 or min_rating > 5):
        return {"error": "min_rating must be between 0 and 5"}
    if max_time_minutes is not None and max_time_minutes < 0:
        return {"error": "max_time_minutes must be positive"}

    try:
        return service.search_recipes(
            query=query,
            ingredients=ingredients,
            category=category,
            meal_type=meal_type,
            difficulty=difficulty,
            max_time_minutes=max_time_minutes,
            min_rating=min_rating,
            special_diet=special_diet,
            limit=limit,
            sort_by=sort_by,
        )
    except CoopAPIError as e:
        logger.error(f"Coop API error in search_recipes: {e}")
        return {"error": f"Coop API error: {str(e)}"}
    except Exception as e:
        logger.exception("Unexpected error in search_recipes")
        return {"error": "An unexpected error occurred while searching recipes"}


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
@mcp.tool(
    "get_recipe",
    title="Hämta recept",
    description="Get detailed recipe information from a Coop recipe page. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.",
    meta={"ui": {"resourceUri": RECIPE_DETAIL_URI}},
)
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
    # Validate at least one parameter provided
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}

    try:
        return service.get_recipe(url=url, recipe_id=recipe_id)
    except CoopAPIError as e:
        logger.error(f"Coop API error in get_recipe: {e}")
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning(f"Invalid input to get_recipe: {e}")
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in get_recipe")
        return {"error": "An unexpected error occurred while fetching the recipe"}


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
        target_servings: Scale ingredients to this number of servings (positive integer).

    Returns:
        dict with recipe name, original servings, ingredient groups,
        and structured ingredients with original/scaled quantities.
    """
    # Validate at least one parameter provided
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}
    if target_servings is not None and target_servings <= 0:
        return {"error": "target_servings must be a positive integer"}

    try:
        return service.get_recipe_ingredients(
            recipe_id=recipe_id,
            url=url,
            target_servings=target_servings,
        )
    except CoopAPIError as e:
        logger.error(f"Coop API error in get_recipe_ingredients: {e}")
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning(f"Invalid input to get_recipe_ingredients: {e}")
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in get_recipe_ingredients")
        return {"error": "An unexpected error occurred while fetching recipe ingredients"}


# Tool 4: Scale recipe ingredients
@mcp.tool(
    "scale_recipe",
    title="Skalera recept",
    description="Scale a recipe's ingredients to a target number of servings. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.",
    meta={"ui": {"resourceUri": RECIPE_DETAIL_URI}},
)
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
    # Validate inputs
    if servings is None or servings <= 0:
        return {"error": "servings must be a positive integer"}
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}

    try:
        return service.scale_recipe(url=url, servings=servings, recipe_id=recipe_id)
    except CoopAPIError as e:
        logger.error(f"Coop API error in scale_recipe: {e}")
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning(f"Invalid input to scale_recipe: {e}")
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in scale_recipe")
        return {"error": "An unexpected error occurred while scaling the recipe"}


# Tool 4: Get recipe categories
@mcp.tool("get_recipe_categories", title="Hämta receptkategorier", description="Get all available recipe categories from Coop Sverige.")
def _get_recipe_categories() -> dict[str, Any]:
    """Get all available recipe categories from Coop API facets."""
    try:
        return service.get_recipe_categories()
    except CoopAPIError as e:
        logger.error(f"Coop API error in get_recipe_categories: {e}")
        return {"error": f"Coop API error: {str(e)}"}
    except Exception as e:
        logger.exception("Unexpected error in get_recipe_categories")
        return {"error": "An unexpected error occurred while fetching categories"}


# Tool 5: Get recipe filters
@mcp.tool("get_recipe_filters", title="Hämta receptfilter", description="Get available filter values and metadata from Coop API facets (categories, meal types, difficulties, special diets, ingredients, etc.).")
def _get_recipe_filters() -> dict[str, Any]:
    """Get available filter values and metadata from Coop API facets."""
    try:
        return service.get_recipe_filters()
    except CoopAPIError as e:
        logger.error(f"Coop API error in get_recipe_filters: {e}")
        return {"error": f"Coop API error: {str(e)}"}
    except Exception as e:
        logger.exception("Unexpected error in get_recipe_filters")
        return {"error": "An unexpected error occurred while fetching filters"}


# Tool 6: Compare recipes
@mcp.tool(
    "compare_recipes",
    title="Jämför recept",
    description="Compare multiple recipes to find similarities and differences. Pass the recipes' 'id' fields from search_recipes results (max 5).",
    meta={"ui": {"resourceUri": RECIPE_COMPARISON_URI}},
)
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
    # Validate inputs
    if recipe_ids is None and urls is None:
        return {"error": "Either recipe_ids or urls must be provided"}
    if recipe_ids and len(recipe_ids) > 5:
        return {"error": "Maximum 5 recipes to compare"}
    if urls and len(urls) > 5:
        return {"error": "Maximum 5 recipes to compare"}
    if recipe_ids and len(recipe_ids) < 2:
        return {"error": "At least 2 recipes required for comparison"}
    if urls and len(urls) < 2:
        return {"error": "At least 2 recipes required for comparison"}

    try:
        return service.compare_recipes(urls=urls or [], external_ids=recipe_ids)
    except CoopAPIError as e:
        logger.error(f"Coop API error in compare_recipes: {e}")
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning(f"Invalid input to compare_recipes: {e}")
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in compare_recipes")
        return {"error": "An unexpected error occurred while comparing recipes"}