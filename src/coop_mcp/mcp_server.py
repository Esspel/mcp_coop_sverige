"""MCP server exposing Coop recipe tools with MCP Apps UI integration."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from fastmcp.apps import FastMCPApp
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse

from . import service
from .config import MAX_LIMIT, MIN_LIMIT
from .coop_api import CoopAPIError

# MCP Apps UI constants - using correct MIME type per MCP Apps spec
RESOURCE_MIME_TYPE = "text/html;profile=mcp-app"
SEARCH_RESULTS_URI = "ui://coop/search"
RECIPE_DETAIL_URI = "ui://coop/detail"
RECIPE_COMPARISON_URI = "ui://coop/compare"

logger = logging.getLogger("coop_mcp")


# Path to the built UI dist directory
_UI_DIST_DIR = Path(__file__).parent / "ui" / "dist"

# Create FastMCP App for MCP Apps UI integration
app = FastMCPApp("Coop Recept")


def create_server() -> FastMCP:
    """Factory function to create a fresh MCP server instance.

    This is useful for testing, to avoid shared state between tests.
    """
    return mcp


# Create FastMCP server instance with FastMCPApp provider
mcp = FastMCP(
    name="Coop Recept",
    instructions=(
        "Coop Sverige recipe tools. "
        "Use these tools to search recipes, get full recipe details, "
        "scale ingredients, and compare recipes. "
        "All tools return structured data and also provide interactive UIs "
        "when used with an MCP Apps-compatible host."
    ),
)

# Add the FastMCPApp provider to the server
mcp.add_provider(app)


# Register HTML resources with the FastMCPApp provider
def _register_ui_resources() -> None:
    """Register the built HTML file as MCP Apps resource."""
    # The single-file build produces index.html with inlined JS and CSS
    widget_path = _UI_DIST_DIR / "index.html"
    if widget_path.exists():
        with open(widget_path, "r", encoding="utf-8") as f:
            html_content = f.read()
        # Register each UI resource via @mcp.resource decorator
        mcp.resource(
            uri=SEARCH_RESULTS_URI,
            name="Coop Search Results",
            description="Interactive search results UI for Coop recipes",
            mime_type=RESOURCE_MIME_TYPE,
        )(lambda: html_content)
        mcp.resource(
            uri=RECIPE_DETAIL_URI,
            name="Coop Recipe Detail",
            description="Interactive recipe detail UI for Coop recipes",
            mime_type=RESOURCE_MIME_TYPE,
        )(lambda: html_content)
        mcp.resource(
            uri=RECIPE_COMPARISON_URI,
            name="Coop Recipe Comparison",
            description="Interactive recipe comparison UI for Coop recipes",
            mime_type=RESOURCE_MIME_TYPE,
        )(lambda: html_content)
        logger.info("Registered MCP Apps UI resources from %s", widget_path)
    else:
        logger.warning(
            "Widget HTML not found at %s."
            " Run 'npm run build' in src/coop_mcp/ui",
            widget_path,
        )


# Call resource registration at import time (will work after build)
try:
    _register_ui_resources()
except Exception as e:
    logger.warning("Could not register UI resources at import: %s", e)


# NOW define tools using @mcp.tool() - resources must already be registered!
# Tool: Search Recipes
@mcp.tool(
    name="search_recipes",
    description=(
        "Search Coop recipes by query, ingredients, and/or category "
        "with advanced Must/Should/MustNot filter logic. "
        "Returns structured search results with recipe IDs, names, descriptions, "
        "images, ratings, cooking times, servings, and URLs. "
        "Also displays an interactive search results UI in MCP Apps-compatible hosts."
    ),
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
    must: list[dict[str, Any]] | None = None,
    should: list[dict[str, Any]] | None = None,
    must_not: list[dict[str, Any]] | None = None,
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
            must=must,
            should=should,
            must_not=must_not,
        )
    except CoopAPIError as e:
        logger.error("Coop API error in search_recipes: %s", e)
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning("Invalid input to search_recipes: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in search_recipes")
        return {"error": "An unexpected error occurred while searching recipes"}


# Tool: Get Recipe Detail
@mcp.tool(
    name="get_recipe",
    description=(
        "Get full recipe details by URL or recipe ID. Returns structured recipe data "
        "including ingredients, instructions, nutrition info, and servings. "
        "Also displays an interactive recipe detail UI in MCP Apps-compatible hosts."
    ),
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
    except Exception:
        logger.exception("Unexpected error in get_recipe")
        return {"error": "An unexpected error occurred while fetching the recipe"}


# Tool: Scale Recipe
@mcp.tool(
    name="scale_recipe",
    description=(
        "Scale recipe ingredients to different serving count. "
        "Returns scaled ingredient quantities and measurements. "
        "Also updates the interactive recipe detail UI in MCP Apps-compatible hosts."
    ),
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
    except Exception:
        logger.exception("Unexpected error in scale_recipe")
        return {"error": "An unexpected error occurred while scaling the recipe"}


# Tool: Compare Recipes
@mcp.tool(
    name="compare_recipes",
    description=(
        "Compare multiple recipes side by side. "
        "Returns structured comparison data including ingredient differences "
        "and similarity scores. Also displays an interactive comparison UI "
        "in MCP Apps-compatible hosts."
    ),
)
async def compare_recipes(
    recipe_ids: list[int | str] | None = None,
    urls: list[str] | None = None,
) -> dict[str, Any]:
    """Compare multiple recipes side by side."""
    # Validate inputs
    if recipe_ids is None and urls is None:
        return {"error": "Either recipe_ids or urls must be provided"}
    if recipe_ids is not None and len(recipe_ids) < 2:
        return {"error": "At least 2 recipes required for comparison"}
    if urls is not None and len(urls) < 2:
        return {"error": "At least 2 recipes required for comparison"}
    if recipe_ids is not None and len(recipe_ids) > 5:
        return {"error": "Maximum 5 recipes can be compared at once"}
    if urls is not None and len(urls) > 5:
        return {"error": "Maximum 5 recipes can be compared at once"}

    try:
        return service.compare_recipes(external_ids=recipe_ids, urls=urls)
    except CoopAPIError as e:
        logger.error("Coop API error in compare_recipes: %s", e)
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning("Invalid input to compare_recipes: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in compare_recipes")
        return {"error": "An unexpected error occurred while comparing recipes"}


# Custom health check route for MCP endpoint
@mcp.custom_route("/healthz", methods=["GET"])
async def health_check(request: Request) -> Any:
    """Health check endpoint for the MCP server."""
    return JSONResponse({"status": "ok"})


# UI Resource routes for MCP Apps (serves the React app built with @openai/apps-sdk-ui)
# These endpoints serve the pre-built widget HTML files


def _serve_widget(widget_name: str) -> HTMLResponse:
    """Serve a widget HTML file from the built dist directory."""
    widget_path = _UI_DIST_DIR / f"{widget_name}.html"
    if widget_path.exists():
        with open(widget_path, "r", encoding="utf-8") as f:
            html_content = f.read()
        return HTMLResponse(
            content=html_content,
            headers={"Content-Type": RESOURCE_MIME_TYPE},
        )
    return HTMLResponse(
        content=(
            f"<html><body><h1>Widget '{widget_name}' not found</h1>"
            f"<p>Run 'npm run build' in src/coop_mcp/ui</p></body></html>"
        ),
        status_code=404,
    )


# Mount static files for assets (JS, CSS, images)
if _UI_DIST_DIR.exists():
    # Add the /ui static route

    # The app is created later in main.py, so we'll mount static files there
    pass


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
        return service.get_recipe_ingredients(
            url=url, recipe_id=recipe_id, target_servings=servings
        )
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_ingredients: %s", e)
        return {"error": f"Coop API error: {str(e)}"}
    except ValueError as e:
        logger.warning("Invalid input to get_recipe_ingredients: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_recipe_ingredients")
        return {"error": "An unexpected error occurred while fetching ingredients"}


# For backward compatibility - expose the mcp instance
__all__ = ["mcp", "create_server"]
