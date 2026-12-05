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

# Path to the built UI dist directory
_UI_DIST_DIR = Path(__file__).parent / "ui" / "dist"

# Create MCP Apps extension
apps = Apps()


def create_server() -> MCPServer:
    """Factory function to create a fresh MCP server instance.

    This is useful for testing, to avoid shared state between tests.
    """
    return mcp


# Create MCP server instance with Apps extension EARLY so @mcp.tool works
mcp = MCPServer(
    name="Coop Recept",
    instructions=(
        "Coop Sverige recipe tools. "
        "Use these tools to search recipes, get full recipe details, "
        "scale ingredients, and compare recipes. "
        "All tools return structured data and also provide interactive UIs "
        "when used with an MCP Apps-compatible host."
    ),
    extensions=[apps],
)


# Register HTML resources with the Apps extension
def _register_ui_resources() -> None:
    """Register the built HTML file as MCP Apps resource."""
    # The single-file build produces index.html with inlined JS and CSS
    widget_path = _UI_DIST_DIR / "index.html"
    if widget_path.exists():
        with open(widget_path, "r", encoding="utf-8") as f:
            html_content = f.read()
        apps.add_html_resource(SEARCH_RESULTS_URI, html_content)
        apps.add_html_resource(RECIPE_DETAIL_URI, html_content)
        apps.add_html_resource(RECIPE_COMPARISON_URI, html_content)
        logger.info("Registered MCP Apps UI resources from %s", widget_path)
    else:
        logger.warning("Widget HTML not found at %s. Run 'npm run build' in src/coop_mcp/ui", widget_path)


# Call resource registration at import time (will work after build)
try:
    _register_ui_resources()
except Exception as e:
    logger.warning("Could not register UI resources at import: %s", e)


# NOW define tools using @apps.tool() - resources must already be registered!
# Tool: Search Recipes
@apps.tool(
    resource_uri=SEARCH_RESULTS_URI,
    name="search_recipes",
    description=(
        "Search Coop recipes by query, ingredients, and/or category. "
        "Returns structured search results with recipe IDs, names, descriptions, "
        "images, ratings, cooking times, servings, and URLs. "
        "Also displays an interactive search results UI in MCP Apps-compatible hosts."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Free text search term (e.g., 'pannkakor').",
            },
            "ingredients": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of ingredient names to include (OR logic, applied locally).",
            },
            "category": {
                "type": "string",
                "description": "Recipe category to filter by (e.g., 'Pannkakor', 'Middag').",
            },
            "meal_type": {
                "type": "string",
                "description": "Meal type (e.g., 'Middag', 'Frukost', 'Brunch', 'Efterrätt').",
            },
            "difficulty": {
                "type": "string",
                "description": "Difficulty level ('Enkel', 'Snabb', 'Medel', 'Avancerad').",
            },
            "max_time_minutes": {
                "type": "integer",
                "description": "Maximum cooking time in minutes (applied locally).",
            },
            "min_rating": {
                "type": "number",
                "description": "Minimum average rating (applied locally).",
            },
            "special_diet": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Special diets (e.g., 'Vegetariskt', 'Veganskt', 'Glutenfritt').",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum results to return (1-50, default 10).",
                "minimum": 1,
                "maximum": 50,
                "default": 10,
            },
            "sort_by": {
                "type": "string",
                "description": "Sort order (not supported by API, no-op).",
            },
        },
        "required": [],
    },
)
async def search_recipes(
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
    """Search Coop recipes by query, ingredients, and/or category."""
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
        logger.error("Coop API error in search_recipes: %s", e)
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning("Invalid input to search_recipes: %s", e)
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in search_recipes")
        return {"error": "An unexpected error occurred while searching recipes"}


# Tool: Get Recipe Detail
@apps.tool(
    resource_uri=RECIPE_DETAIL_URI,
    name="get_recipe",
    description=(
        "Get full recipe details by URL or recipe ID. Returns structured recipe data "
        "including ingredients, instructions, nutrition info, and servings. "
        "Also displays an interactive recipe detail UI in MCP Apps-compatible hosts."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "url": {
                "type": "string",
                "description": "URL of the Coop recipe page, i.e. the 'url' field from search_recipes results.",
            },
            "recipe_id": {
                "type": ["string", "integer"],
                "description": "Recipe ID from search_recipes results. This is the same value as externalId in the Coop detail API.",
            },
        },
        "required": [],
    },
)
async def get_recipe(
    url: str | None = None,
    recipe_id: int | str | None = None,
) -> dict[str, Any]:
    """Get full recipe details by URL or recipe ID."""
    # Validate inputs
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}

    try:
        return service.get_recipe(url=url, recipe_id=recipe_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe: %s", e)
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning("Invalid input to get_recipe: %s", e)
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in get_recipe")
        return {"error": "An unexpected error occurred while fetching the recipe"}


# Tool: Scale Recipe
@apps.tool(
    resource_uri=RECIPE_DETAIL_URI,
    name="scale_recipe",
    description=(
        "Scale recipe ingredients to different serving count. "
        "Returns scaled ingredient quantities and measurements. "
        "Also updates the interactive recipe detail UI in MCP Apps-compatible hosts."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "servings": {
                "type": "integer",
                "description": "New number of servings (positive integer).",
                "minimum": 1,
            },
            "url": {
                "type": "string",
                "description": "URL of the Coop recipe page, i.e. the 'url' field from search_recipes results. Optional if recipe_id is provided.",
            },
            "recipe_id": {
                "type": ["string", "integer"],
                "description": "Recipe ID from search_recipes results. This is the same value as externalId in the Coop detail API.",
            },
        },
        "required": ["servings"],
    },
)
async def scale_recipe(
    servings: int,
    url: str | None = None,
    recipe_id: int | str | None = None,
) -> dict[str, Any]:
    """Scale recipe ingredients to different serving count."""
    # Validate inputs
    if servings is None or servings <= 0:
        return {"error": "servings must be a positive integer"}
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}

    try:
        return service.scale_recipe(url=url, servings=servings, recipe_id=recipe_id)
    except CoopAPIError as e:
        logger.error("Coop API error in scale_recipe: %s", e)
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning("Invalid input to scale_recipe: %s", e)
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in scale_recipe")
        return {"error": "An unexpected error occurred while scaling the recipe"}


# Tool: Compare Recipes
@apps.tool(
    resource_uri=RECIPE_COMPARISON_URI,
    name="compare_recipes",
    description=(
        "Compare multiple recipes side by side. "
        "Returns structured comparison data including ingredient differences and similarity scores. "
        "Also displays an interactive comparison UI in MCP Apps-compatible hosts."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "recipe_ids": {
                "type": "array",
                "items": {"type": ["string", "integer"]},
                "description": "List of recipe IDs from search_recipes results (max 5). This is the preferred method as it uses the detail API.",
                "maxItems": 5,
            },
            "urls": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Alternative list of Coop recipe page URLs from search results (max 5).",
                "maxItems": 5,
            },
        },
        "required": [],
    },
)
async def compare_recipes(
    recipe_ids: list[int | str] | None = None,
    urls: list[str] | None = None,
) -> dict[str, Any]:
    """Compare multiple recipes."""
    # Validate inputs
    if recipe_ids is None and urls is None:
        return {"error": "Either recipe_ids or urls must be provided"}
    if recipe_ids and len(recipe_ids) > 5:
        return {"error": "Maximum 5 recipes can be compared at once"}
    if urls and len(urls) > 5:
        return {"error": "Maximum 5 recipes can be compared at once"}
    # Must have at least 2 recipes total
    total_recipes = (len(recipe_ids) if recipe_ids else 0) + (len(urls) if urls else 0)
    if total_recipes < 2:
        return {"error": "At least 2 recipes required for comparison"}

    try:
        return service.compare_recipes(urls=urls or [], external_ids=recipe_ids or [])
    except CoopAPIError as e:
        logger.error("Coop API error in compare_recipes: %s", e)
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning("Invalid input to compare_recipes: %s", e)
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in compare_recipes")
        return {"error": "An unexpected error occurred while comparing recipes"}


# Tool: Get Recipe Ingredients (no UI - just data)
@mcp.tool(
    name="get_recipe_ingredients",
    description=(
        "Extract just the ingredients list from a recipe. "
        "Returns structured ingredient data with quantities and units."
    ),
)
async def get_recipe_ingredients(
    url: str | None = None,
    recipe_id: int | str | None = None,
    servings: int | None = None,
) -> dict[str, Any]:
    """Get just the ingredients list from a recipe."""
    # Validate inputs
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}
    if servings is not None and servings <= 0:
        return {"error": "servings must be a positive integer"}

    try:
        return service.get_recipe_ingredients(url=url, recipe_id=recipe_id, servings=servings)
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_ingredients: %s", e)
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning("Invalid input to get_recipe_ingredients: %s", e)
        return {"error": str(e)}
    except Exception as e:
        logger.exception("Unexpected error in get_recipe_ingredients")
        return {"error": "An unexpected error occurred while fetching ingredients"}