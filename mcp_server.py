"""MCP server exposing Coop recipe tools with MCP Apps UI integration."""

from __future__ import annotations

import logging
from typing import Any
from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse, HTMLResponse, FileResponse
from mcp.server.mcpserver import MCPServer
from mcp.server.apps import Apps

from . import service
from .coop_api import CoopAPIError
from .config import MAX_LIMIT, MIN_LIMIT

# MCP Apps UI constants - using correct MIME type per MCP Apps spec
RESOURCE_MIME_TYPE = "text/html;profile=mcp-app"
SEARCH_RESULTS_URI = "ui://coop/search"
RECIPE_DETAIL_URI = "ui://coop/detail"
RECIPE_COMPARISON_URI = "ui://coop/compare"

logger = logging.getLogger("coop_mcp")


# Create MCP Apps extension
apps = Apps()


def create_server() -> MCPServer:
    """Factory function to create a fresh MCP server instance.

    This is useful for testing, to avoid shared state between tests.
    """
    return mcp


# Create MCP server instance with Apps extension
mcp = MCPServer(
    name="Coop Recept",
    instructions=(
        "Coop Sverige recipe tools. "
        "Use these tools to search recipes, get full recipe details, "
        "scale ingredients, and compare multiple recipes."
    ),
    extensions=[apps],
)


# Custom health check route for MCP endpoint
@mcp.custom_route("/healthz", methods=["GET"])
async def health_check(request: Request) -> Any:
    """Health check endpoint for the MCP server."""
    return JSONResponse({"status": "ok"})


# UI Resource routes for MCP Apps (serves the React app built with @openai/apps-sdk-ui)
# These endpoints serve the pre-built widget HTML files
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


@mcp.custom_route("/ui/search", methods=["GET"])
async def ui_search(request: Request) -> Any:
    """Serve the search results widget."""
    return _serve_widget("index")


@mcp.custom_route("/ui/detail", methods=["GET"])
async def ui_detail(request: Request) -> Any:
    """Serve the recipe detail widget."""
    return _serve_widget("detail")


@mcp.custom_route("/ui/compare", methods=["GET"])
async def ui_compare(request: Request) -> Any:
    """Serve the recipe comparison widget."""
    return _serve_widget("compare")


@mcp.custom_route("/ui/assets/{file_path:path}", methods=["GET"])
async def ui_assets(request: Request) -> Any:
    """Serve static assets (fonts, images, etc.)."""
    file_path = request.path_params["file_path"]
    asset_path = Path(__file__).parent / "ui" / "assets" / file_path
    if asset_path.exists():
        return FileResponse(asset_path)
    return JSONResponse({"error": "Asset not found"}, status_code=404)


# Register HTML resources with the Apps extension
def _register_ui_resources() -> None:
    """Register the built HTML files as MCP Apps resources."""
    import json

    # Read and register each widget's HTML
    for widget_name, uri in [
        ("index", SEARCH_RESULTS_URI),
        ("detail", RECIPE_DETAIL_URI),
        ("compare", RECIPE_COMPARISON_URI),
    ]:
        widget_path = _UI_DIST_DIR / f"{widget_name}.html"
        if widget_path.exists():
            with open(widget_path, "r", encoding="utf-8") as f:
                html_content = f.read()
            apps.add_html_resource(uri, html_content)
        else:
            logger.warning(f"Widget HTML not found: {widget_path}")


# Call registration at import time (will work after build)
try:
    _register_ui_resources()
except Exception as e:
    logger.debug(f"UI resources not yet available (run build first): {e}")


# Tool 1: Search recipes
@mcp.tool(
    "search_recipes",
    title="Sök recept",
    description="Search Coop recipes by query, ingredients, category, meal type, difficulty, max time, rating, special diet.",
)
@apps.tool(
    "search_recipes",
    resource_uri=SEARCH_RESULTS_URI,
    title="Sök recept",
    description="Search Coop recipes by query, ingredients, category, meal type, difficulty, max time, rating, special diet.",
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

        ingredients: List of ingredient names to include (OR logic, applied locally).

        category: Recipe category to filter by (e.g., "Pannkakor", "Middag").

        meal_type: Meal type (e.g., "Middag", "Frukost", "Brunch", "Efterrätt").

        difficulty: Difficulty level ("Enkel", "Snabb").

        max_time_minutes: Maximum cooking time in minutes (applied locally).

        min_rating: Minimum average rating (applied locally).

        special_diet: Special diets (e.g., "Vegetariskt", "Veganskt", "Glutenfritt").

        limit: Maximum results to return (1-50, default 10).

        sort_by: Sort order (not supported by API, no-op).

    Returns:
        dict with keys: total, returned, items (list of recipes), categories (list of category names).
    """
    # Validate limit
    if limit < MIN_LIMIT or limit > MAX_LIMIT:
        return {"error": f"limit must be between {MIN_LIMIT} and {MAX_LIMIT}"}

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
    except ValueError as e:
        logger.warning(f"Invalid input to search_recipes: {e}")
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in search_recipes")
        return {"error": "An unexpected error occurred while searching recipes"}


# Tool 2: Get recipe
@mcp.tool(
    "get_recipe",
    title="Hämta recept",
    description="Get detailed recipe information from a Coop recipe page. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.",
)
@apps.tool(
    "get_recipe",
    resource_uri=RECIPE_DETAIL_URI,
    title="Hämta recept",
    description="Get detailed recipe information from a Coop recipe page. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.",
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


# Tool 3: Scale recipe
@mcp.tool(
    "scale_recipe",
    title="Skalera recept",
    description="Scale a recipe's ingredients to a different number of servings. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.",
)
@apps.tool(
    "scale_recipe",
    title="Skalera recept",
    description="Scale a recipe's ingredients to a different number of servings. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.",
)
def _scale_recipe(
    servings: int,
    url: str | None = None,
    recipe_id: int | str | None = None,
) -> dict[str, Any]:
    """Scale recipe ingredients to different serving count.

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
@mcp.tool("get_recipe_filters", title="Hämta receptfilter", description="Get all available filter values and metadata from Coop Sverige.")
def _get_recipe_filters() -> dict[str, Any]:
    """Get all available filter values and metadata from Coop API."""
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
)
@apps.tool(
    "compare_recipes",
    resource_uri=RECIPE_COMPARISON_URI,
    title="Jämför recept",
    description="Compare multiple recipes to find similarities and differences. Pass the recipes' 'id' fields from search_recipes results (max 5).",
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
        return service.compare_recipes(urls=urls or [], external_ids=recipe_ids or [])
    except CoopAPIError as e:
        logger.error(f"Coop API error in compare_recipes: {e}")
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning(f"Invalid input to compare_recipes: {e}")
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in compare_recipes")
        return {"error": "An unexpected error occurred while comparing recipes"}


# Tool 7: Get recipe ingredients
@mcp.tool(
    "get_recipe_ingredients",
    title="Hämta receptingredienser",
    description="Get structured ingredients with optional scaling for a Coop recipe. Pass the recipe's 'id' from search_recipes results (preferred) or 'url' as a fallback.",
)
def _get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
    servings: int | None = None,
) -> dict[str, Any]:
    """Get structured ingredients for a recipe, with optional scaling.

    Args:
        recipe_id: Recipe ID from search_recipes results.
        url: URL of the Coop recipe page. Optional if recipe_id is provided.
        servings: Optional number of servings to scale ingredients to.

    Returns:
        dict with structured ingredients grouped by category, optionally scaled.
    """
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}
    if servings is not None and servings <= 0:
        return {"error": "servings must be a positive integer"}

    try:
        return service.get_recipe_ingredients(url=url, recipe_id=recipe_id, servings=servings)
    except CoopAPIError as e:
        logger.error(f"Coop API error in get_recipe_ingredients: {e}")
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning(f"Invalid input to get_recipe_ingredients: {e}")
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in get_recipe_ingredients")
        return {"error": "An unexpected error occurred while fetching ingredients"}