"""MCP server exposing Coop recipe tools with MCP Apps UI integration."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import aiohttp
from coop_api.exceptions import CoopAPIError
from fastmcp import FastMCP
from fastmcp.apps import FastMCPApp
from fastmcp.apps.config import AppConfig
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import service
from .config import MAX_LIMIT, MIN_LIMIT, load_config
from .coop_api import CoopAsyncClient

# MCP Apps UI constants - using correct MIME type per MCP Apps spec
RESOURCE_MIME_TYPE = "text/html;profile=mcp-app"
SEARCH_RESULTS_URI = "ui://coop/search"
RECIPE_DETAIL_URI = "ui://coop/detail"
RECIPE_COMPARISON_URI = "ui://coop/compare"

# UI metadata for tools - links tools to their UI resources
SEARCH_UI_META = {
    "ui": AppConfig(
        resource_uri=SEARCH_RESULTS_URI,
        visibility=["model", "app"],
    ).model_dump(by_alias=True, exclude_none=True)
}
RECIPE_DETAIL_UI_META = {
    "ui": AppConfig(
        resource_uri=RECIPE_DETAIL_URI,
        visibility=["model", "app"],
    ).model_dump(by_alias=True, exclude_none=True)
}
RECIPE_COMPARISON_UI_META = {
    "ui": AppConfig(
        resource_uri=RECIPE_COMPARISON_URI,
        visibility=["model", "app"],
    ).model_dump(by_alias=True, exclude_none=True)
}

logger = logging.getLogger("coop_mcp")


# Path to the built UI dist directory
_UI_DIST_DIR = Path(__file__).parent / "ui" / "dist"

# Create FastMCP App for MCP Apps UI integration
app = FastMCPApp("Coop Recept")


@asynccontextmanager
async def lifespan(server: FastMCP) -> AsyncIterator[None]:
    """Lifespan to create and close the CoopAsyncClient in the correct event loop."""
    cfg = load_config()
    client: CoopAsyncClient | None = None
    session: aiohttp.ClientSession | None = None

    try:
        session = aiohttp.ClientSession()
        client = CoopAsyncClient(
            session=session,
            session_cookie=cfg.session_cookie or "",
        )
        server.coop_client = client  # type: ignore[attr-defined]
    except Exception as exc:
        logger.warning("Failed to create CoopAsyncClient: %s", exc)
        if session:
            await session.close()

    try:
        yield
    finally:
        if client:
            await client.close()
            server.coop_client = None  # type: ignore[attr-defined]
        elif session:
            await session.close()


def create_server() -> FastMCP:
    """Return the module-level MCP server instance (singleton).

    Note: This returns a shared instance, not a fresh one. For tests needing
    isolation, create a new FastMCP instance directly.
    """
    return mcp


# Create FastMCP server instance with FastMCPApp provider
mcp = FastMCP(
    name="Coop Recept",
    lifespan=lifespan,
    instructions=(
        "Coop Sverige recipe tools. "
        "Search recipes, get details, scale ingredients, compare recipes, "
        "manage shopping lists, loyalty balance, personal offers, and stores."
    ),
)

# Add FastMCPApp as a provider so its tools/resources are available
mcp.add_provider(app)


# ============================================================
# RESOURCES (MCP Apps UI)
# ============================================================


@mcp.resource(SEARCH_RESULTS_URI, mime_type=RESOURCE_MIME_TYPE)
async def search_results_ui() -> str:
    """Return the search results interactive UI."""
    if _UI_DIST_DIR.exists():
        index_file = _UI_DIST_DIR / "index.html"
        if index_file.exists():
            return index_file.read_text(encoding="utf-8")
    return "<html><body>UI not built. Run 'npm run build' in src/coop_mcp/ui</body></html>"


@mcp.resource(RECIPE_DETAIL_URI, mime_type=RESOURCE_MIME_TYPE)
async def recipe_detail_ui() -> str:
    """Return the recipe detail interactive UI."""
    if _UI_DIST_DIR.exists():
        detail_file = _UI_DIST_DIR / "detail.html"
        if detail_file.exists():
            return detail_file.read_text(encoding="utf-8")
    return "<html><body>UI not built. Run 'npm run build' in src/coop_mcp/ui</body></html>"


@mcp.resource(RECIPE_COMPARISON_URI, mime_type=RESOURCE_MIME_TYPE)
async def recipe_comparison_ui() -> str:
    """Return the recipe comparison interactive UI."""
    if _UI_DIST_DIR.exists():
        compare_file = _UI_DIST_DIR / "compare.html"
        if compare_file.exists():
            return compare_file.read_text(encoding="utf-8")
    return "<html><body>UI not built. Run 'npm run build' in src/coop_mcp/ui</body></html>"


# ============================================================
# HEALTH ENDPOINT
# ============================================================


@mcp.custom_route("/healthz", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    """Health check endpoint."""
    return JSONResponse({"status": "ok"})


# ============================================================
# RECIPE TOOLS (existing)
# ============================================================


@mcp.tool(
    name="search_recipes",
    description=(
        "Search Coop recipes by query, ingredients, and/or category "
        "with advanced Must/Should/MustNot filter logic. "
        "Returns structured search results with recipe IDs, names, descriptions, "
        "images, ratings, cooking times, servings, and URLs. "
        "Also displays an interactive search results UI in MCP Apps-compatible hosts."
    ),
    meta=SEARCH_UI_META,
)
async def search_recipes(
    query: str = "",
    ingredients: list[str] | None = None,
    category: str | None = None,
    meal_type: list[str] | None = None,
    difficulty: str | None = None,
    max_time_minutes: int | None = None,
    min_rating: float | None = None,
    special_diet: list[str] | None = None,
    limit: int | None = None,
    sort_by: str | None = None,
    must: list[dict[str, Any]] | None = None,
    should: list[dict[str, Any]] | None = None,
    must_not: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:

    if query and len(query) > 200:
        query = query[:200]

    if limit is not None:
        if limit < MIN_LIMIT or limit > MAX_LIMIT:
            return {"error": f"limit must be between {MIN_LIMIT} and {MAX_LIMIT}"}

    try:
        result = await service.search_recipes(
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
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in search_recipes: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in search_recipes")
        return {"error": "An unexpected error occurred while searching recipes"}


@mcp.tool(
    name="get_recipe",
    description=(
        "Get full recipe details by ID or URL. Returns structured recipe data "
        "with ingredients, instructions, nutrition info, images, and metadata. "
        "Also displays an interactive recipe detail UI in MCP Apps-compatible hosts."
    ),
    meta=RECIPE_DETAIL_UI_META,
)
async def get_recipe(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}

    try:
        result = await service.get_recipe(recipe_id=recipe_id, url=url)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_recipe")
        return {"error": "An unexpected error occurred while fetching recipe"}


@mcp.tool(
    name="get_recipe_ingredients",
    description=(
        "Get parsed ingredient list for a recipe by ID or URL. "
        "Returns structured ingredients with quantities, units, and notes. "
        "Useful for shopping list generation."
    ),
)
async def get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}

    try:
        result = await service.get_recipe_ingredients(recipe_id=recipe_id, url=url)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_ingredients: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_recipe_ingredients")
        return {"error": "An unexpected error occurred while fetching ingredients"}


@mcp.tool(
    name="scale_recipe",
    description=(
        "Scale recipe ingredients to different serving count. "
        "Returns scaled ingredient quantities and measurements. "
        "Also updates the interactive recipe detail UI in MCP Apps-compatible hosts."
    ),
    meta=RECIPE_DETAIL_UI_META,
)
async def scale_recipe(
    servings: int,
    url: str | None = None,
    recipe_id: int | str | None = None,
) -> dict[str, Any]:
    if servings <= 0:
        return {"error": "servings must be a positive integer"}

    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}

    try:
        result = await service.scale_recipe(servings=servings, url=url, recipe_id=recipe_id)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in scale_recipe: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in scale_recipe")
        return {"error": "An unexpected error occurred while scaling the recipe"}


@mcp.tool(
    name="compare_recipes",
    description=(
        "Compare multiple recipes side by side. "
        "Returns structured comparison data with ingredients, nutrition, "
        "cooking times, and ratings. "
        "Also displays an interactive comparison UI in MCP Apps-compatible hosts."
    ),
    meta=RECIPE_COMPARISON_UI_META,
)
async def compare_recipes(
    recipe_ids: list[int | str] | None = None,
    urls: list[str] | None = None,
) -> dict[str, Any]:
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
        result = await service.compare_recipes(recipe_ids=recipe_ids, urls=urls)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in compare_recipes: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in compare_recipes")
        return {"error": "An unexpected error occurred while comparing recipes"}


@mcp.tool(
    name="get_recipe_categories",
    description="Get available recipe categories from Coop.",
)
async def get_recipe_categories() -> dict[str, Any]:
    try:
        result = await service.get_recipe_categories()
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_categories: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_recipe_categories")
        return {"error": "An unexpected error occurred while fetching categories"}


@mcp.tool(
    name="get_recipe_filters",
    description=(
        "Get available recipe filter options "
        "(categories, meal types, difficulties, special diets)."
    ),
)
async def get_recipe_filters() -> dict[str, Any]:
    try:
        result = await service.get_filter_metadata()
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_filters: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_recipe_filters")
        return {"error": "An unexpected error occurred while fetching filters"}


# ============================================================
# LOYALTY TOOLS
# ============================================================


@mcp.tool(
    name="get_loyalty_balance",
    description=(
        "Get Coop loyalty balance (MedMera points, cash balance, "
        "and membership tier info). Requires session cookie authentication."
    ),
)
async def get_loyalty_balance() -> dict[str, Any]:
    try:
        result = await service.get_loyalty_balance()
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_loyalty_balance: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_loyalty_balance")
        return {"error": "An unexpected error occurred while fetching loyalty balance"}


@mcp.tool(
    name="get_loyalty_summary",
    description=(
        "Get yearly loyalty summary with total points earned, spent, "
        "and purchase statistics. Requires session cookie authentication."
    ),
)
async def get_loyalty_summary(year: int | None = None) -> dict[str, Any]:
    try:
        result = await service.get_loyalty_summary(year=year)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_loyalty_summary: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_loyalty_summary")
        return {"error": "An unexpected error occurred while fetching loyalty summary"}


@mcp.tool(
    name="get_loyalty_timeline",
    description=(
        "Get loyalty timeline with recent transactions, points events, "
        "and rewards history. Requires session cookie authentication."
    ),
)
async def get_loyalty_timeline(limit: int = 50) -> dict[str, Any]:
    try:
        result = await service.get_loyalty_timeline(limit=limit)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_loyalty_timeline: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_loyalty_timeline")
        return {"error": "An unexpected error occurred while fetching loyalty timeline"}


# ============================================================
# SHOPPING LIST TOOLS
# ============================================================


@mcp.tool(
    name="get_shopping_lists",
    description=(
        "Get all shopping lists for the authenticated user. Requires session cookie authentication."
    ),
)
async def get_shopping_lists() -> dict[str, Any]:
    try:
        result = await service.get_shopping_lists()
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_shopping_lists: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_shopping_lists")
        return {"error": "An unexpected error occurred while fetching shopping lists"}


@mcp.tool(
    name="create_shopping_list",
    description=("Create a new shopping list. Requires session cookie authentication."),
)
async def create_shopping_list(name: str) -> dict[str, Any]:
    if not name or not name.strip():
        return {"error": "Shopping list name cannot be empty"}

    try:
        result = await service.create_shopping_list(name=name.strip())
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in create_shopping_list: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in create_shopping_list")
        return {"error": "An unexpected error occurred while creating shopping list"}


@mcp.tool(
    name="delete_shopping_list",
    description=("Delete a shopping list by ID. Requires session cookie authentication."),
)
async def delete_shopping_list(shopping_list_id: str | int) -> dict[str, Any]:
    try:
        result = await service.delete_shopping_list(shopping_list_id=shopping_list_id)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in delete_shopping_list: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in delete_shopping_list")
        return {"error": "An unexpected error occurred while deleting shopping list"}


@mcp.tool(
    name="add_shopping_list_item",
    description=("Add an item to a shopping list. Requires session cookie authentication."),
)
async def add_shopping_list_item(
    shopping_list_id: str | int,
    name: str,
    quantity: float | None = None,
    unit: str | None = None,
    placement: str | None = None,
) -> dict[str, Any]:
    try:
        result = await service.add_shopping_list_item(
            shopping_list_id=shopping_list_id,
            name=name,
            quantity=quantity,
            unit=unit,
            placement=placement,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in add_shopping_list_item: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in add_shopping_list_item")
        return {"error": "An unexpected error occurred while adding shopping list item"}


@mcp.tool(
    name="update_shopping_list_item",
    description=("Update an item in a shopping list. Requires session cookie authentication."),
)
async def update_shopping_list_item(
    shopping_list_id: str | int,
    product_id: str | int,
    name: str | None = None,
    quantity: float | None = None,
    unit: str | None = None,
    placement: str | None = None,
    is_checked: bool | None = None,
    external_ingredient_id: str | int | None = None,
) -> dict[str, Any]:
    try:
        result = await service.update_shopping_list_item(
            shopping_list_id=shopping_list_id,
            product_id=product_id,
            name=name,
            quantity=quantity,
            unit=unit,
            placement=placement,
            is_checked=is_checked,
            external_ingredient_id=external_ingredient_id,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in update_shopping_list_item: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in update_shopping_list_item")
        return {"error": "An unexpected error occurred while updating shopping list item"}


@mcp.tool(
    name="delete_shopping_list_item",
    description=("Delete an item from a shopping list. Requires session cookie authentication."),
)
async def delete_shopping_list_item(
    shopping_list_id: str | int,
    product_id: str | int | list[str | int],
) -> dict[str, Any]:
    try:
        result = await service.delete_shopping_list_item(
            shopping_list_id=shopping_list_id,
            product_id=product_id,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in delete_shopping_list_item: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in delete_shopping_list_item")
        return {"error": "An unexpected error occurred while deleting shopping list item"}


@mcp.tool(
    name="toggle_shopping_list_item",
    description=(
        "Toggle checked state of a shopping list item. Requires session cookie authentication."
    ),
)
async def toggle_shopping_list_item(
    shopping_list_id: str | int,
    product_id: str | int,
    is_checked: bool,
) -> dict[str, Any]:
    try:
        result = await service.update_shopping_list_item(
            shopping_list_id=shopping_list_id,
            product_id=product_id,
            is_checked=is_checked,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in toggle_shopping_list_item: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in toggle_shopping_list_item")
        return {"error": "An unexpected error occurred while toggling shopping list item"}


@mcp.tool(
    name="execute_shopping_list_actions",
    description=(
        "Execute multiple shopping list actions in batch (add, update, delete items). "
        "Requires session cookie authentication."
    ),
)
async def execute_shopping_list_actions(
    actions: list[dict[str, Any]],
) -> dict[str, Any]:
    if not actions:
        return {"error": "At least one action must be provided"}

    try:
        result = await service.execute_shopping_list_actions(actions)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in execute_shopping_list_actions: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in execute_shopping_list_actions")
        return {"error": "An unexpected error occurred while executing shopping list actions"}


@mcp.tool(
    name="add_offer_to_shopping_list",
    description=(
        "Add a personal offer to a shopping list. Requires session cookie authentication."
    ),
)
async def add_offer_to_shopping_list(
    shopping_list_id: str | int,
    offer: Any,
) -> dict[str, Any]:
    try:
        result = await service.add_offer_to_shopping_list(
            shopping_list_id=shopping_list_id,
            offer=offer,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in add_offer_to_shopping_list: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in add_offer_to_shopping_list")
        return {"error": "An unexpected error occurred while adding offer to shopping list"}


# ============================================================
# PERSONAL OFFERS TOOLS
# ============================================================


@mcp.tool(
    name="get_personal_offers",
    description=(
        "Get personal offers for the authenticated user. Requires session cookie authentication."
    ),
)
async def get_personal_offers(
    category: str | None = None,
    store_id: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    try:
        result = await service.get_personal_offers(
            category=category,
            store_id=store_id,
            limit=limit,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_personal_offers: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_personal_offers")
        return {"error": "An unexpected error occurred while fetching personal offers"}


@mcp.tool(
    name="activate_offer",
    description=(
        "Activate a personal offer by identifier. Requires session cookie authentication."
    ),
)
async def activate_offer(identifier: str) -> dict[str, Any]:
    if not identifier:
        return {"error": "Offer identifier cannot be empty"}

    try:
        result = await service.activate_personal_offer(identifier=identifier)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in activate_offer: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in activate_offer")
        return {"error": "An unexpected error occurred while activating offer"}


@mcp.tool(
    name="deactivate_offer",
    description=(
        "Deactivate a personal offer by identifier. Requires session cookie authentication."
    ),
)
async def deactivate_offer(identifier: str) -> dict[str, Any]:
    if not identifier:
        return {"error": "Offer identifier cannot be empty"}

    try:
        result = await service.deactivate_offer(identifier=identifier)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in deactivate_offer: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in deactivate_offer")
        return {"error": "An unexpected error occurred while deactivating offer"}


# ============================================================
# STORE TOOLS
# ============================================================


@mcp.tool(
    name="get_favorite_stores",
    description=(
        "Get favorite stores for the authenticated user. Requires session cookie authentication."
    ),
)
async def get_favorite_stores() -> dict[str, Any]:
    try:
        result = await service.get_favorite_stores()
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_favorite_stores: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_favorite_stores")
        return {"error": "An unexpected error occurred while fetching favorite stores"}


@mcp.tool(
    name="get_stores_by_coordinates",
    description=("Get stores near given coordinates. Returns store info with distance."),
)
async def get_stores_by_coordinates(
    latitude: float,
    longitude: float,
) -> dict[str, Any]:
    try:
        result = await service.get_stores_by_coordinates(
            latitude=latitude,
            longitude=longitude,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_stores_by_coordinates: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_stores_by_coordinates")
        return {"error": "An unexpected error occurred while fetching stores by coordinates"}


@mcp.tool(
    name="get_store_info",
    description=("Get detailed store information by ledger account number."),
)
async def get_store_info(ledger_account_number: str | int) -> dict[str, Any]:
    try:
        result = await service.get_store_info(ledger_account_number=ledger_account_number)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_store_info: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_store_info")
        return {"error": "An unexpected error occurred while fetching store info"}


@mcp.tool(
    name="get_sorting_groups",
    description=("Get product sorting groups/categories for a store."),
)
async def get_sorting_groups(store_ledger_account_number: str | int) -> dict[str, Any]:
    try:
        result = await service.get_sorting_groups(
            store_ledger_account_number=store_ledger_account_number
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_sorting_groups: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_sorting_groups")
        return {"error": "An unexpected error occurred while fetching sorting groups"}


# ============================================================
# PURCHASE HISTORY TOOLS
# ============================================================


@mcp.tool(
    name="get_purchase_history",
    description=(
        "Get purchase history for the authenticated user. Requires session cookie authentication."
    ),
)
async def get_purchase_history(
    year: int,
    month: int,
) -> dict[str, Any]:
    try:
        result = await service.get_purchase_history(year=year, month=month)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_purchase_history: %s", e)
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_purchase_history")
        return {"error": "An unexpected error occurred while fetching purchase history"}


# For backward compatibility - expose the mcp instance
__all__ = ["mcp", "create_server"]
