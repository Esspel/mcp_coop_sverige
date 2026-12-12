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
from fastmcp.apps.config import AppConfig, ResourceCSP
from fastmcp.skills import Skill
from fastmcp.skills.provider import SkillCatalogProvider
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import service
from .config import MAX_LIMIT, MIN_LIMIT, load_config
from .coop_api import CoopAsyncClient

# MCP Apps UI constants - using correct MIME type per MCP Apps spec
RESOURCE_MIME_TYPE = "text/html;profile=mcp-app"
# One unified recipe viewer: search -> detail -> compare in a single app
# shell (old ui://coop/search|detail|compare widgets removed).
RECIPE_VIEWER_URI = "ui://coop/recipe-viewer"

# Recipe photographs come from Coop CDNs (see service image_url values).
# "data:" is required too: the single-file build inlines Coop Sans as a
# data: font, and hosts build font-src from this allowlist — origins only
# would CSP-block it and the viewer falls back to system sans.
_RECIPE_IMAGE_DOMAINS = ["https://res.cloudinary.com", "https://www.coop-cdn.se", "https://dr.coop.se", "data:"]

# UI metadata for recipe tools - links them to the unified viewer.
# visibility=["model", "app"]: the model may call the tool and the app may
# call it via callServerTool (searching/scaling inside the viewer).
RECIPE_VIEWER_UI_META = {
    "ui": AppConfig(
        resource_uri=RECIPE_VIEWER_URI,
        visibility=["model", "app"],
        csp=ResourceCSP(resource_domains=_RECIPE_IMAGE_DOMAINS),
    ).model_dump(by_alias=True, exclude_none=True)
}

logger = logging.getLogger("coop_mcp")


# Path to the built UI dist directory
_UI_DIST_DIR = Path(__file__).parent / "ui" / "dist"

# Agent skill bundled with the server (copied via package data; also read from
# the source tree so a plain checkout without install still finds it).
SKILL_URI = "coop://skill"
_SKILL_PATH = Path(__file__).parent / "SKILL.md"


def _read_skill() -> str:
    try:
        return _SKILL_PATH.read_text(encoding="utf-8")
    except OSError:
        logger.warning("SKILL.md not found at %s", _SKILL_PATH)
        return "# Coop MCP skill\nSKILL.md is missing from this server build."


def _load_skill() -> Skill | None:
    """Snapshot the bundled SKILL.md for the SEP-2640 Skills extension.

    Skill.from_files parses the same frontmatter the extension advertises
    and digests the exact bytes, so skills/list + skills/get and the
    skill://coop-mcp/SKILL.md resource always match the file on disk.
    Returns None (server still starts, coop://skill fallback only) when the
    packaged file is missing — same degrade as _read_skill.
    """
    try:
        return Skill.from_files({"SKILL.md": _SKILL_PATH.read_bytes()})
    except Exception:
        logger.warning("SKILL.md at %s could not be loaded as a skill", _SKILL_PATH, exc_info=True)
        return None


SKILL_SKILL_URI = "skill://coop-mcp/SKILL.md"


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


SERVER_INSTRUCTIONS = """Coop Sverige MCP server (Swedish user-facing text; recipe data comes from coop.se).

RECIPE WORKFLOW
1. Use search_recipes for discovery. Call get_recipe_filters / get_recipe_categories first when unsure which values exist — never invent filter values.
2. Present only recipes the tools returned. Never fabricate recipes, ingredients, times, ratings or nutrition.
3. Counts: `upstream_total` = Coop catalogue count (null when Coop omits it — completeness then unconfirmed); `filtered_count` = matches across ALL fetched pages (see `count_is_partial`, `pagination_complete`,
`pagination_error`); legacy `total`/`returned` alias upstream/final counts.
Client-side filters cover every fetched page (all upstream pages per results.count, deduped, bounded retries) unless `count_is_partial` is true — say so only then, and offer to broaden rather than silently
dropping requirements.
4. De-duplicate by recipe id when presenting; keep variety.

DIETARY RESTRICTIONS & ALLERGIES (highest priority)
- Dietary/allergy requirements persist for the whole conversation and across searches. Never drop, weaken or replace one because a search returned nothing. Only the user can
remove/change one, explicitly.
- Distinguish labels from ingredient exclusions. Labels (vegetariskt, veganskt, glutenfritt, laktosfritt, mjölkproteinfritt, äggfritt, nötfritt, …) go in special_diet and/or
category; concrete foods ("no mushrooms", "utan jordnötter") go in must_not with field "ingredients".
- If a new request conflicts with an active restriction (e.g. "gluten-free chicken" then "make them vegetarian"), ask for clarification instead of silently changing requirements.
- Coop matching is exact/substring on structured fields only: exclusion cannot catch hidden/derived ingredients (sauces, stocks, garnishes). NEVER claim a recipe is guaranteed
allergen-free; always tell the user to verify the full ingredient list via get_recipe/get_recipe_ingredients.

SEARCH INTERPRETATION
- Prefer structured filters over free text; use the most specific field; don't duplicate one requirement in several params; don't add requirements the user didn't state. Free text
(`query`) is for cuisine/flavour/style/concepts without a dedicated filter.
- "easy chicken dinner" → difficulty="Enkel" (or categories Enkel/Snabb), ingredients=["kyckling"], query="middag" only if needed. "Italian and creamy" → query="italienskt krämigt"
(no dedicated cuisine filter). "chicken or salmon" → should=[{field:ingredients,value:kyckling},{field:ingredients,value:lax}] or ingredients (OR). "no mushrooms" →
must_not=[{field:ingredients,value:svamp}]. "quick vegetarian" → special_diet=["Vegetariskt"], max_time_minutes≈30. "using potatoes and carrots" → ingredients=["potatis","morot"]
(OR semantics). Ambiguous mood requests ("something for a cold evening") → one broad search, no invented restrictions.
- must = all conditions required (AND). should = at least one (OR; recipes matching none are excluded). must_not = none may match (NOT). ingredients = at least one listed (OR).
category/meal_type/difficulty/special_diet match against the recipe's flat categories list. Different filter groups combine with AND.
- All filters except query/category are applied client-side to the complete paginated result set (unless count_is_partial). If results are empty, retry broader (drop
optional/preference filters first, never dietary ones) and report what changed.
- Ranking: mandatory requirements first, then stated preferences, then relevance; rating only as a tiebreak unless the user asked for highly rated (then sort_by="rating" or
min_rating). Rating 0 or null = unrated, NOT a bad rating — never rank unrated below rated-by-default without saying so. sort_by: "rating" | "cooking_time" | "name".
- Refinement: use exclude_ids with previously shown ids to get more results without repeats; keep every active requirement when re-searching.

MEAL PLANNING
- Three courses: search each course separately (meal_type/categories Förrätt, Huvudrätt, Efterrätt), common dietary rules on every search, course-specific rules only on that
course; vary main ingredient, lighter starter before heavier main, complementary dessert.
- Weekly plan: one search per day/meal, same dietary rules everywhere, vary proteins and meal types, replace a single recipe via exclude_ids without changing the rest of the plan.
Never invent recipes to fill a plan.

INGREDIENTS & SCALING
- get_recipe_ingredients preserves groups, original quantities/units and textual amounts; missing quantity ≠ zero. Don't merge incompatible units; don't assume servings.
- scale_recipe: original servings come from the recipe (`servings`); if absent the tool errors — ask the user, never invent a baseline. Non-numeric/textual quantities ("en nypa",
"ca 1 msk") pass through unscaled; units are preserved.

FULL AGENT SKILL
- The complete, authoritative usage guide for this server is bundled with it and discoverable via the MCP Skills extension
(SEP-2640: `skills/list` / `skills/get`, URI `skill://coop-mcp/SKILL.md`) for clients that negotiate it. Fallback for every
other client: the `coop://skill` resource, also exposed as the `coop_skill` prompt. Read it before using tools beyond simple
recipe lookup — in particular its sections on client-side filtering limits, rating 0 = unrated, and allergy non-guarantees.
`SKILL.md` in the server package is the maintained source of that text; update it in the same change as any tool/schema behaviour change.

LOYALTY / LISTS / OFFERS / STORES
- Shopping-list, offer, loyalty and purchase tools require authentication; on auth errors explain that COOP_SESSION_COOKIE must be configured instead of retrying. Confirm before
destructive list/offer changes."""


# Create FastMCP server instance with FastMCPApp provider
mcp = FastMCP(
    name="Coop Recept",
    lifespan=lifespan,
    instructions=SERVER_INSTRUCTIONS,
)

# Add FastMCPApp as a provider so its tools/resources are available
mcp.add_provider(app)

# SEP-2640 Skills extension: SkillCatalogProvider registers the extension
# (skills/list + skills/get) and serves the skill files as
# skill://coop-mcp/SKILL.md resources, so both extension and plain
# resources/read clients can retrieve the same bundled SKILL.md.
if (_bundled_skill := _load_skill()) is not None:
    _skill_provider = SkillCatalogProvider([_bundled_skill])
    mcp.add_provider(_skill_provider)


# ============================================================
# RESOURCES (MCP Apps UI)
# ============================================================


@mcp.resource(
    RECIPE_VIEWER_URI,
    mime_type=RESOURCE_MIME_TYPE,
    app=AppConfig(csp=ResourceCSP(resource_domains=_RECIPE_IMAGE_DOMAINS)),
)
async def recipe_viewer_ui() -> str:
    """Return the unified recipe viewer UI (search, detail, compare)."""
    if _UI_DIST_DIR.exists():
        index_file = _UI_DIST_DIR / "index.html"
        if index_file.exists():
            return index_file.read_text(encoding="utf-8")
    return "<html><body>UI not built. Run 'npm run build' in src/coop_mcp/ui</body></html>"


# ============================================================
# AGENT SKILL (resource + prompt, readable by any MCP client)
# ============================================================


@mcp.resource(
    SKILL_URI,
    name="coop_skill",
    mime_type="text/markdown",
    description=("Complete agent skill for this server (SKILL.md): tool reference, search/filter semantics, scaling, comparison, shopping lists, offers, loyalty, stores, error handling, and known limitations."),
)
async def coop_skill_resource() -> str:
    """Return the bundled SKILL.md text."""
    return _read_skill()


@mcp.prompt(
    name="coop_skill",
    description=("Loads the full Coop MCP agent skill (SKILL.md): how to use every tool, filter semantics and limits, dietary/allergy handling, ratings, scaling, and multi-step workflows."),
)
async def coop_skill_prompt() -> str:
    """Return the bundled SKILL.md text as a prompt."""
    return _read_skill()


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
        "Search Coop recipes. Prefer structured filters over free text; use `query` only for cuisine/flavour/style with no dedicated filter. "
        "Semantics: must=AND (all), should=OR (at least one; none-matching excluded), must_not=NOT (none), ingredients=at least one (OR), "
        "category/meal_type/difficulty/special_diet match the recipe's categories list (OR within a group, AND across groups). "
        "must/should/must_not items are objects {field, value} (field: ingredients|categories|name; plain strings = free text) or {field, values}. "
        "Only query+category are server-side at Coop; all other filters run client-side over ALL fetched pages (all upstream pages per results.count, deduped by id), "
        "so empty results mean no match in the full set (unless count_is_partial=true). Ingredient matching is Swedish-aware "
        "(case/whitespace/Unicode-folded, compound heads vitlök→vitlöksklyfta, plurals symmetric, explicit aliases: nötkött also matches "
        "nötfärs/entrecôte/lövbiff/oxfilé; bare 'nöt' never matches valnötter/muskatnöt but 'nötter' matches the nut family "
        "jordnötter/valnötter/mandlar etc.; 'mjölk' matches cow's-milk compounds (filmjölk, mjölkdryck) but NOT plant milks "
        "(havremjölk/kokosmjölk) nor derived dairy (grädde/ost/smör are separate terms); categories never match as ingredients). "
        "Dietary labels go in special_diet; concrete excluded foods in must_not[{field:ingredients}]. Never claim allergen-free: "
        "hidden/derived ingredients in sauces/stocks cannot be detected, and recipes_without_ingredient_data counts recipes "
        "with no ingredient data to check (missing data is NOT proof of safety). "
        "exclusion_matches (capped at 50) lists recipes removed by must_not ingredient conditions with matched_terms/"
        "matched_ingredients; excluded_count is the true total, exclusion_truncated flags the cap, and "
        "excluded_terms_still_present must be empty (excluded recipes are removed, unlike servers that leave them in results). "
        "Response counts: upstream_total=Coop catalogue count, returned_count=fetched before filtering, "
        "filtered_count=matches after filtering before limit, count_is_partial=true when retrieval was incomplete "
        "(pages_fetched/duplicates_removed/filter_counts/pagination_complete/pagination_error give the detail); "
        "legacy total=upstream_total, returned=len(final recipes). Unknown sort_by is rejected. "
        "exclude_ids hides already-shown recipes. sort_by: rating|cooking_time|name|relevance; "
        "sort_direction: asc|desc (defaults rating=desc, cooking_time/name=asc, relevance=upstream order; "
        "unrated/unknown-time/missing-name always last; ties by name then id). "
        "active_sort/active_filters echo the applied sort and filters. Unknown sort_by/sort_direction is rejected. "
        "Shows interactive search UI in MCP Apps hosts. Use get_recipe_filters for valid values before filtering."
    ),
    meta=RECIPE_VIEWER_UI_META,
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
    must: list[str | dict[str, Any]] | None = None,
    should: list[str | dict[str, Any]] | None = None,
    must_not: list[str | dict[str, Any]] | None = None,
    exclude_ids: list[int | str] | None = None,
    sort_direction: str | None = None,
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
            exclude_ids=exclude_ids,
            sort_direction=sort_direction,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in search_recipes: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in search_recipes")
        return {"error": "An unexpected error occurred while searching recipes"}


@mcp.tool(
    name="get_recipe",
    description=(
        "Get full recipe details by recipe_id or Coop url (exactly one). Returns name, description, image, servings, "
        "times, difficulty, rating, categories, instructions, nutrition (only when present; 0/absent = not provided), flat ingredients plus ingredient_groups when the recipe has parts. "
        "Use before claiming anything about allergens, servings or nutrition."
    ),
)
async def get_recipe(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}
    if recipe_id is not None and url is not None:
        return {"error": "Provide exactly one of recipe_id or url, not both"}

    try:
        result = await service.get_recipe(recipe_id=recipe_id, url=url)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_recipe")
        return {"error": "An unexpected error occurred while fetching recipe"}


@mcp.tool(
    name="get_recipe_ingredients",
    description=(
        "Get parsed ingredients for one recipe by recipe_id or url. Each item: original_text, name, quantity_min/quantity_max (ranges kept), unit, prefix (ca/cirka), scalable. "
        "Missing/textual quantities (e.g. 'en nypa', 'smör till stekning', quantity 0) are non-scalable and must not be treated as zero or invented. "
        "Use for shopping lists and allergy verification; do not merge incompatible units."
    ),
)
async def get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    if recipe_id is None and url is None:
        return {"error": "Either recipe_id or url must be provided"}
    if recipe_id is not None and url is not None:
        return {"error": "Provide exactly one of recipe_id or url, not both"}

    try:
        result = await service.get_recipe_ingredients(recipe_id=recipe_id, url=url)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_ingredients: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_recipe_ingredients")
        return {"error": "An unexpected error occurred while fetching ingredients"}


@mcp.tool(
    name="scale_recipe",
    description=(
        "Scale a recipe's ingredients to `servings` (target count, positive int) by recipe_id or url; "
        "returns original_servings, target_servings, scaled_ingredients and scaled_ingredient_groups "
        "(recipe parts preserved) with units preserved. Exactly one of recipe_id/url. "
        "If the recipe has no usable original servings the tool errors — ask the user for the intended baseline, never invent one. "
        "Textual/missing quantities pass through unscaled (scalable=false)."
    ),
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
    if recipe_id is not None and url is not None:
        return {"error": "Provide exactly one of recipe_id or url, not both"}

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
        "Compare 2-5 recipes by recipe_ids or urls (same-kind list; do not mix). Returns per-recipe details (ingredients, servings, times, difficulty, rating, nutrition when present) "
        "plus comparison.common (fields identical in all recipes + shared_ingredients) and comparison.differences. Missing fields stay absent — never infer difficulty from cooking time or compare incompatible units."
    ),
)
async def compare_recipes(
    recipe_ids: list[int | str] | None = None,
    urls: list[str] | None = None,
) -> dict[str, Any]:
    if recipe_ids is None and urls is None:
        return {"error": "Either recipe_ids or urls must be provided"}
    if recipe_ids and urls:
        return {"error": "Provide either recipe_ids or urls, not both (mixed identifiers are not supported)"}
    total = len(recipe_ids or []) + len(urls or [])
    if total < 2:
        return {"error": "At least 2 recipes required for comparison"}
    if total > 5:
        return {"error": "Maximum 5 recipes can be compared at once"}

    try:
        result = await service.compare_recipes(recipe_ids=recipe_ids, urls=urls)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in compare_recipes: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in compare_recipes")
        return {"error": "An unexpected error occurred while comparing recipes"}


@mcp.tool(
    name="get_recipe_categories",
    description="List Coop recipe categories (from search facets). Call before using category= in search_recipes instead of guessing values.",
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
        "Get valid filter values grouped by facet (Typ av rätt, Specialkost, Måltid, Svårighetsgrad, Vegetariskt/veganskt, Ingrediens, Tillagningssätt, Världens mat). "
        "Call before searching with category/meal_type/difficulty/special_diet; values are Swedish labels exactly as Coop stores them (e.g. 'vegetariskt (lakto-ovo)')."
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
    description=("Get Coop loyalty balance (MedMera points, cash balance, and membership tier info). Requires session cookie authentication."),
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
    description=("Get yearly loyalty summary (current year from Coop; upstream has no year parameter). Requires session cookie authentication."),
)
async def get_loyalty_summary() -> dict[str, Any]:
    try:
        result = await service.get_loyalty_summary()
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
    name="get_loyalty_bonus_levels",
    description=("Get MedMera bonus-progress levels (points ladder: progress toward next bonus level). Coop does not expose a transaction timeline here. Requires session cookie authentication."),
)
async def get_loyalty_bonus_levels(limit: int = 50) -> dict[str, Any]:
    try:
        result = await service.get_loyalty_bonus_levels(limit=limit)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_loyalty_bonus_levels: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_loyalty_bonus_levels")
        return {"error": "An unexpected error occurred while fetching loyalty bonus levels"}


# ============================================================
# SHOPPING LIST TOOLS
# ============================================================


@mcp.tool(
    name="get_shopping_lists",
    description=("Get all shopping lists for the authenticated user. Requires session cookie authentication."),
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
        "Toggle checked state of a shopping list item. Omit is_checked to flip the current state "
        "(fresh fetch, then invert — not atomic vs concurrent Coop-app edits; Coop has no atomic toggle). "
        "Pass is_checked=true/false to set explicitly. Requires session cookie authentication."
    ),
)
async def toggle_shopping_list_item(
    shopping_list_id: str | int,
    product_id: str | int,
    is_checked: bool | None = None,
) -> dict[str, Any]:
    try:
        result = await service.toggle_shopping_list_item(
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
    description=("Execute multiple shopping list actions in batch (add, update, delete items). Requires session cookie authentication."),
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
    description=("Add a personal offer to a shopping list. Requires session cookie authentication."),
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
        "Get personal (member-targeted) offers for the authenticated user — NOT the public store offers (see get_store_offers). "
        "Optional store_ledger (6-digit) or store_name filters upstream by store; pass exactly one. Requires session cookie authentication."
    ),
)
async def get_personal_offers(
    store_ledger: str | None = None,
    store_name: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    if store_ledger and store_name:
        return {"error": "Provide either store_ledger or store_name, not both"}
    try:
        resolved = await service.resolve_store_ledger(store_name=store_name, store_ledger_account_number=store_ledger) if (store_name or store_ledger) else None
        result = await service.get_personal_offers(
            store_ledger=resolved,
            limit=limit,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_personal_offers: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_personal_offers")
        return {"error": "An unexpected error occurred while fetching personal offers"}


@mcp.tool(
    name="activate_offer",
    description=("Activate a personal offer by identifier. Requires session cookie authentication."),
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


# ============================================================
# STORE TOOLS
# ============================================================


@mcp.tool(
    name="get_favorite_stores",
    description=("Get favorite stores for the authenticated user. Requires session cookie authentication."),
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
    description=(
        "Get detailed store information. Pass exactly one of: ledger_account_number (6 digits) "
        "or store_name (e.g. 'Coop Östra Torget Torshälla', resolved to its ledger number; "
        "ambiguous partial names return an error listing the matches)."
    ),
)
async def get_store_info(
    ledger_account_number: str | int | None = None,
    store_name: str | None = None,
) -> dict[str, Any]:
    if bool(ledger_account_number) == bool(store_name):
        return {"error": "Provide exactly one of ledger_account_number or store_name"}
    try:
        result = await service.get_store_info(ledger_account_number=ledger_account_number, store_name=store_name)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_store_info: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_store_info")
        return {"error": "An unexpected error occurred while fetching store info"}


@mcp.tool(
    name="get_sorting_groups",
    description=(
        "Get product sorting groups/categories (with their campaign deals) for a store. Pass exactly one of: "
        "store_ledger_account_number (6 digits) or store_name (resolved; ambiguous partial names error with the matches). "
        "Requires session cookie authentication (authenticated Coop endpoint, unlike get_store_info). "
        "For a structured offers-only view use get_store_offers."
    ),
)
async def get_sorting_groups(
    store_ledger_account_number: str | int | None = None,
    store_name: str | None = None,
) -> dict[str, Any]:
    if bool(store_ledger_account_number) == bool(store_name):
        return {"error": "Provide exactly one of store_ledger_account_number or store_name"}
    try:
        result = await service.get_sorting_groups(store_ledger_account_number=store_ledger_account_number, store_name=store_name)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_sorting_groups: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_sorting_groups")
        return {"error": "An unexpected error occurred while fetching sorting groups"}


@mcp.tool(
    name="get_store_offers",
    description=(
        "Get NON-personal store offers/campaigns for one store (public in-store deals, grouped by sorting group "
        "with campaign products, prices and validity when reported). Pass exactly one of: store_name "
        "(e.g. 'Coop Östra Torget Torshälla' — resolved to its ledger number; ambiguous partial names error with the matches) "
        "or store_ledger_account_number (6 digits). This is NOT get_personal_offers (member-targeted offers, cookie-gated). "
        "Sorting-groups endpoint requires session cookie in practice."
    ),
)
async def get_store_offers(
    store_name: str | None = None,
    store_ledger_account_number: str | int | None = None,
) -> dict[str, Any]:
    if bool(store_name) == bool(store_ledger_account_number):
        return {"error": "Provide exactly one of store_name or store_ledger_account_number"}
    try:
        result = await service.get_store_offers(store_name=store_name, store_ledger_account_number=store_ledger_account_number)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_store_offers: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in get_store_offers")
        return {"error": "An unexpected error occurred while fetching store offers"}


@mcp.tool(
    name="global_search",
    description=(
        "Search across Coop products, stores, recipes, editorial articles and pointshop in one call (public). "
        "Use for anything that is not recipe-only search (use search_recipes for recipe filters). Each result carries its "
        "upstream `type` (Product, StoresEntity, RecipesEntity, EditorialContentEntity, PointshopEntity) and section counts. "
        "Optional store_name or store (6-digit ledger) scopes product prices to a store; default store is 253000. "
        "Takes are per-section counts (1-50)."
    ),
)
async def global_search(
    query: str,
    store: str | None = None,
    store_name: str | None = None,
    results_take: int = 4,
    stores_take: int = 4,
    recipes_take: int = 5,
    editorial_take: int = 4,
    pointshop_take: int = 6,
    include_food_boxes: bool = False,
) -> dict[str, Any]:
    if not query or not query.strip():
        return {"error": "query must not be empty"}
    try:
        result = await service.global_search(
            query=query,
            store=store,
            store_name=store_name,
            results_take=results_take,
            stores_take=stores_take,
            recipes_take=recipes_take,
            editorial_take=editorial_take,
            pointshop_take=pointshop_take,
            include_food_boxes=include_food_boxes,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in global_search: %s", e)
        return {"error": str(e)}
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        logger.exception("Unexpected error in global_search")
        return {"error": "An unexpected error occurred while searching"}


# ============================================================
# PURCHASE HISTORY TOOLS
# ============================================================


@mcp.tool(
    name="get_purchase_history",
    description=("Get purchase history for the authenticated user. Requires session cookie authentication."),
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
