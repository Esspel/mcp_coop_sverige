"""MCP server exposing Coop recipe tools with MCP Apps UI integration."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from coop_api.exceptions import CoopAPIError
from fastmcp import FastMCP
from fastmcp.apps import FastMCPApp
from fastmcp.apps.config import AppConfig, ResourceCSP
from fastmcp.exceptions import ToolError
from fastmcp.skills import Skill
from fastmcp.skills.provider import SkillCatalogProvider
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import __version__ as _server_version
from . import service
from .auth import init_db, update_user_cookie
from .config import MAX_LIMIT, MIN_LIMIT
from .service import _log_safe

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


def safe_mcp_tool(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator: wrap an MCP tool so errors never leak internals to clients
    and third-party data is sanitized before returning.

    Catches ``CoopAPIError`` (upstream responses may contain cookies/tokens),
    ``ValueError`` (validation messages may echo user input), and generic
    exceptions, logging the full server-side detail via ``_log_safe`` and
    returning a generic message to the client. Auth failures (401) and
    ToolErrors we raise intentionally (e.g. from ``update_coop_cookie``) are
    re-raised as-is so clients get meaningful auth/session errors.

    Return values are passed through ``_sanitize_output`` so data from Coop's
    API (recipe names, descriptions, etc.) cannot inject scripts or HTML into
    MCP client UIs.
    """
    from functools import wraps

    @wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        from .service import _safe_error

        try:
            result = await func(*args, **kwargs)
            return _sanitize_output(result)
        except ToolError:
            # Intentionally raised by the tool itself (e.g. auth/session errors).
            raise
        except CoopAPIError as e:
            logger.error("Coop API error in %s: %s", func.__name__, _log_safe(e))
            raise ToolError(_safe_error(e))
        except ValueError as e:
            logger.error("Validation error in %s: %s", func.__name__, _log_safe(e))
            raise ToolError(_safe_error(e))
        except Exception as e:
            logger.exception("Unexpected error in %s", func.__name__)
            raise ToolError(_safe_error(e))

    return wrapper


# ---------------------------------------------------------------------------
# Output sanitization (third-party data safety)
# ---------------------------------------------------------------------------


def _sanitize_output(value: Any) -> Any:
    """Recursively strip dangerous content from third-party data.

    Removes ``<script>`` blocks and common HTML event-handler attributes
    from strings so Coop API data (recipe names, descriptions, offers)
    cannot inject scripts into MCP client UIs. Non-string values pass
    through unchanged. Structured containers (dict/list/tuple) are
    recursed into.
    """
    if isinstance(value, str):
        return _sanitize_str(value)
    if isinstance(value, dict):
        return {k: _sanitize_output(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_output(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_sanitize_output(v) for v in value)
    return value


_SCRIPT_RE = re.compile(r"<script\b[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_EVENT_ATTR_RE = re.compile(r"\s(on\w+)\s*=\s*[\"'][^\"']*[\"']", re.IGNORECASE)


def _sanitize_str(text: str) -> str:
    text = _SCRIPT_RE.sub("", text)
    text = _EVENT_ATTR_RE.sub("", text)
    return text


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
    """Lifespan: initialize the user database on startup.

    The CoopAsyncClient is no longer a shared singleton — it is created
    per-request per authenticated user in the auth middleware (security.py),
    so each user's session cookie is isolated to their own requests.
    """
    init_db()  # Create users/audit_log tables if missing
    try:
        yield
    finally:
        pass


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
# version=: without it the handshake reports the fastmcp library version (4.2.7).

mcp = FastMCP(
    name="Coop Recept",
    version=_server_version,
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
# AUTH TOOLS (per-user session management)
# ============================================================


@mcp.tool(
    name="update_coop_cookie",
    description=(
        "Update the authenticated user's Coop session cookie (.AspNetCore.Cookies). "
        "Use when the cookie has expired or rotated (401/Invalid session cookie from Coop). "
        "The new cookie is encrypted at rest and used only for your own requests — no other "
        "user can read or use it. Requires authentication via MCP-API-Key."
    ),
)
@safe_mcp_tool
async def update_coop_cookie(new_cookie: str) -> dict[str, Any]:
    """Update the current user's Coop session cookie."""
    from .auth import get_current_user

    user = get_current_user()
    if user is None:
        raise ToolError("Not authenticated — MCP-API-Key required")

    if not new_cookie or not new_cookie.strip():
        raise ToolError("new_cookie must not be empty")
    if len(new_cookie.strip()) < 10:
        raise ToolError("Cookie appears too short — check the value")

    ok = update_user_cookie(user["id"], new_cookie.strip())
    if not ok:
        raise ToolError("User not found")

    return {"success": True, "username": user["username"]}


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
@safe_mcp_tool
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
            raise ToolError(f"limit must be between {MIN_LIMIT} and {MAX_LIMIT}")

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
        raise ToolError(str(e))
    except ValueError as e:
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in search_recipes")
        raise ToolError("An unexpected error occurred while searching recipes")


@mcp.tool(
    name="get_recipe",
    description=(
        "Get full recipe details by recipe_id or Coop url (exactly one). Returns name, description, image, servings, "
        "times, difficulty, rating, categories, instructions, nutrition (only when present; 0/absent = not provided), flat ingredients plus ingredient_groups when the recipe has parts. "
        "Use before claiming anything about allergens, servings or nutrition."
    ),
)
@safe_mcp_tool
async def get_recipe(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    if recipe_id is None and url is None:
        raise ToolError("Either recipe_id or url must be provided")
    if recipe_id is not None and url is not None:
        raise ToolError("Provide exactly one of recipe_id or url, not both")

    try:
        result = await service.get_recipe(recipe_id=recipe_id, url=url)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe: %s", e)
        raise ToolError(str(e))
    except ValueError as e:
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_recipe")
        raise ToolError("An unexpected error occurred while fetching recipe")


@mcp.tool(
    name="get_recipe_ingredients",
    description=(
        "Get parsed ingredients for one recipe by recipe_id or url. Each item: original_text, name, quantity_min/quantity_max (ranges kept), unit, prefix (ca/cirka), scalable. "
        "Missing/textual quantities (e.g. 'en nypa', 'smör till stekning', quantity 0) are non-scalable and must not be treated as zero or invented. "
        "Use for shopping lists and allergy verification; do not merge incompatible units."
    ),
)
@safe_mcp_tool
async def get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    if recipe_id is None and url is None:
        raise ToolError("Either recipe_id or url must be provided")
    if recipe_id is not None and url is not None:
        raise ToolError("Provide exactly one of recipe_id or url, not both")

    try:
        result = await service.get_recipe_ingredients(recipe_id=recipe_id, url=url)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_ingredients: %s", e)
        raise ToolError(str(e))
    except ValueError as e:
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_recipe_ingredients")
        raise ToolError("An unexpected error occurred while fetching ingredients")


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
@safe_mcp_tool
async def scale_recipe(
    servings: int,
    url: str | None = None,
    recipe_id: int | str | None = None,
) -> dict[str, Any]:
    if servings <= 0:
        raise ToolError("servings must be a positive integer")

    if recipe_id is None and url is None:
        raise ToolError("Either recipe_id or url must be provided")
    if recipe_id is not None and url is not None:
        raise ToolError("Provide exactly one of recipe_id or url, not both")

    try:
        result = await service.scale_recipe(servings=servings, url=url, recipe_id=recipe_id)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in scale_recipe: %s", e)
        raise ToolError(str(e))
    except ValueError as e:
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in scale_recipe")
        raise ToolError("An unexpected error occurred while scaling the recipe")


@mcp.tool(
    name="compare_recipes",
    description=(
        "Compare 2-5 recipes by recipe_ids or urls (same-kind list; do not mix). Returns per-recipe details (ingredients, servings, times, difficulty, rating, nutrition when present) "
        "plus comparison.common (fields identical in all recipes + shared_ingredients) and comparison.differences. Missing fields stay absent — never infer difficulty from cooking time or compare incompatible units."
    ),
)
@safe_mcp_tool
async def compare_recipes(
    recipe_ids: list[int | str] | None = None,
    urls: list[str] | None = None,
) -> dict[str, Any]:
    if recipe_ids is None and urls is None:
        raise ToolError("Either recipe_ids or urls must be provided")
    if recipe_ids and urls:
        raise ToolError("Provide either recipe_ids or urls, not both (mixed identifiers are not supported)")
    total = len(recipe_ids or []) + len(urls or [])
    if total < 2:
        raise ToolError("At least 2 recipes required for comparison")
    if total > 5:
        raise ToolError("Maximum 5 recipes can be compared at once")

    try:
        result = await service.compare_recipes(recipe_ids=recipe_ids, urls=urls)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in compare_recipes: %s", e)
        raise ToolError(str(e))
    except ValueError as e:
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in compare_recipes")
        raise ToolError("An unexpected error occurred while comparing recipes")


@mcp.tool(name="get_recipe_categories", description="Retrieves recipe categories with optional scope (list/tree) and specific category ID. Scope: 'list' (flat), 'tree' (hierarchical), 'by_id' (single category). Replaces get_recipe_category_list, get_recipe_categories, and get_recipe_categories_by_id.")
@safe_mcp_tool
async def get_recipe_categories(scope: str = "list", category_id: Optional[str] = None) -> dict:
    try:
        if scope == "by_id" and category_id:
            result = await service.get_recipe_categories_by_id(recipe_id=category_id)
        elif scope == "tree":
            result = await service.get_recipe_categories()
        else:
            result = await service.get_recipe_category_list()
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to get recipe categories: {e}")



@mcp.tool(
    name="get_recipe_filters",
    description=(
        "Get valid filter values grouped by facet (Typ av rätt, Specialkost, Måltid, Svårighetsgrad, Vegetariskt/veganskt, Ingrediens, Tillagningssätt, Världens mat). "
        "Call before searching with category/meal_type/difficulty/special_diet; values are Swedish labels exactly as Coop stores them (e.g. 'vegetariskt (lakto-ovo)')."
    ),
)
@safe_mcp_tool
async def get_recipe_filters() -> dict[str, Any]:
    try:
        result = await service.get_filter_metadata()
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_filters: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_recipe_filters")
        raise ToolError("An unexpected error occurred while fetching filters")


# ============================================================
# LOYALTY TOOLS
# ============================================================


@mcp.tool(name="get_loyalty_summary", description="Combined balance and tier info. Replaces get_loyalty_balance and get_loyalty_summary.")
@safe_mcp_tool
async def get_loyalty_summary() -> dict:
    try:
        balance = await service.get_loyalty_balance()
        summary = await service.get_loyalty_summary()
        return {"balance": balance, "summary": summary}
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to get loyalty summary: {e}")



@mcp.tool(
    name="get_loyalty_bonus_levels",
    description=("Get MedMera bonus-progress levels (points ladder: progress toward next bonus level). Coop does not expose a transaction timeline here. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_loyalty_bonus_levels(limit: int = 50) -> dict[str, Any]:
    try:
        result = await service.get_loyalty_bonus_levels(limit=limit)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_loyalty_bonus_levels: %s", e)
        raise ToolError(str(e))
    except ValueError as e:
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_loyalty_bonus_levels")
        raise ToolError("An unexpected error occurred while fetching loyalty bonus levels")


# ============================================================
# SHOPPING LIST TOOLS
# ============================================================


@mcp.tool(name="get_shopping_lists", description="Returns all shopping lists (regular + smart). Use include_smart=true to include smart lists. Replaces get_shopping_lists and get_smart_shopping_lists.")
@safe_mcp_tool
async def get_shopping_lists(include_smart: bool = True) -> dict:
    try:
        lists = await service.get_shopping_lists()
        result = {"lists": lists}
        if include_smart:
            smart = await service.get_smart_shopping_lists()
            result["smart_lists"] = smart
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to get shopping lists: {e}")



@mcp.tool(
    name="execute_shopping_list_actions",
    description=("Execute multiple shopping list actions in batch (add, update, delete items). Requires session cookie authentication."),
)
@safe_mcp_tool
async def execute_shopping_list_actions(
    actions: list[dict[str, Any]],
) -> dict[str, Any]:
    if not actions:
        raise ToolError("At least one action must be provided")

    try:
        result = await service.execute_shopping_list_actions(actions)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in execute_shopping_list_actions: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in execute_shopping_list_actions")
        raise ToolError("An unexpected error occurred while executing shopping list actions")


@mcp.tool(name="activate_offer", description="Activates a personal or store offer. Replaces activate_offer and purchase_offer. Use offer_type='personal' or 'store'.")
@safe_mcp_tool
async def activate_offer(offer_id: str, offer_type: str = "personal") -> dict:
    try:
        if offer_type == "store":
            result = await service.purchase_offer(offer_id=offer_id)
        else:
            result = await service.activate_personal_offer(identifier=offer_id)
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to activate offer: {e}")



@mcp.tool(
    name="get_favorite_stores",
    description=("Get favorite stores for the authenticated user. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_favorite_stores() -> dict[str, Any]:
    try:
        result = await service.get_favorite_stores()
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_favorite_stores: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_favorite_stores")
        raise ToolError("An unexpected error occurred while fetching favorite stores")


@mcp.tool(
    name="get_stores_by_coordinates",
    description=("Get nearest stores to given coordinates (default 10 nearest; limit caps the result size)."),
)
@safe_mcp_tool
async def get_stores_by_coordinates(
    latitude: float,
    longitude: float,
    limit: int = 10,
) -> dict[str, Any]:
    try:
        result = await service.get_stores_by_coordinates(
            latitude=latitude,
            longitude=longitude,
            limit=limit,
        )
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_stores_by_coordinates: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_stores_by_coordinates")
        raise ToolError("An unexpected error occurred while fetching stores by coordinates")


@mcp.tool(
    name="get_store_info",
    description=(
        "Get detailed store information. Pass exactly one of: ledger_account_number (6 digits) "
        "or store_name (e.g. 'Coop Östra Torget Torshälla', resolved to its ledger number; "
        "ambiguous partial names return an error listing the matches). "
        "include_flyers=True also returns current store flyers (API v7)."
    ),
)
@safe_mcp_tool
async def get_store_info(
    ledger_account_number: str | int | None = None,
    store_name: str | None = None,
    include_flyers: bool = False,
) -> dict[str, Any]:
    if bool(ledger_account_number) == bool(store_name):
        raise ToolError("Provide exactly one of ledger_account_number or store_name")
    try:
        result = await service.get_store_info(ledger_account_number=ledger_account_number, store_name=store_name, include_flyers=include_flyers)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_store_info: %s", e)
        raise ToolError(str(e))
    except ValueError as e:
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_store_info")
        raise ToolError("An unexpected error occurred while fetching store info")


@mcp.tool(
    name="get_sorting_groups",
    description=(
        "Get product sorting groups/categories (with their campaign deals) for a store. Pass exactly one of: "
        "store_ledger_account_number (6 digits) or store_name (resolved; ambiguous partial names error with the matches). "
        "Requires session cookie authentication (authenticated Coop endpoint, unlike get_store_info). "
        "For a structured offers-only view use get_store_offers."
    ),
)
@safe_mcp_tool
async def get_sorting_groups(
    store_ledger_account_number: str | int | None = None,
    store_name: str | None = None,
) -> dict[str, Any]:
    if bool(store_ledger_account_number) == bool(store_name):
        raise ToolError("Provide exactly one of store_ledger_account_number or store_name")
    try:
        result = await service.get_sorting_groups(store_ledger_account_number=store_ledger_account_number, store_name=store_name)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_sorting_groups: %s", e)
        raise ToolError(str(e))
    except ValueError as e:
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_sorting_groups")
        raise ToolError("An unexpected error occurred while fetching sorting groups")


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
@safe_mcp_tool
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
        raise ToolError("query must not be empty")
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
        raise ToolError(str(e))
    except ValueError as e:
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in global_search")
        raise ToolError("An unexpected error occurred while searching")


# ============================================================
# PURCHASE HISTORY TOOLS
# ============================================================


@mcp.tool(
    name="get_purchase_history",
    description=(
        "Get purchase history for the authenticated user: per-purchase date, store name/ledger "
        "(resolved from the name), amount (monetaryValue) and transaction type. Upstream serves no "
        "per-purchase items/points/bonus, so points_earned/bonus_earned are null and items []. "
        "Requires session cookie authentication."
    ),
)
@safe_mcp_tool
async def get_purchase_history(
    year: int,
    month: int,
) -> dict[str, Any]:
    try:
        result = await service.get_purchase_history(year=year, month=month)
        return result
    except CoopAPIError as e:
        logger.error("Coop API error in get_purchase_history: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_purchase_history")
        raise ToolError("An unexpected error occurred while fetching purchase history")


# ============================================================
# LOYALTY / ACCOUNT
# ============================================================


@mcp.tool(
    name="get_household",
    description=("Get the authenticated user's household (members). Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_household() -> dict[str, Any]:
    try:
        return await service.get_household()
    except CoopAPIError as e:
        logger.error("Coop API error in get_household: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_household")
        raise ToolError("An unexpected error occurred in get_household")


@mcp.tool(
    name="get_associations",
    description=("Get the authenticated user's Coop associations (memberships). Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_associations() -> dict[str, Any]:
    try:
        return await service.get_associations()
    except CoopAPIError as e:
        logger.error("Coop API error in get_associations: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_associations")
        raise ToolError("An unexpected error occurred in get_associations")


@mcp.tool(
    name="get_eligible_for_points",
    description=("Check whether the authenticated user is eligible to earn Coop points. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_eligible_for_points() -> dict[str, Any]:
    try:
        return await service.get_eligible_for_points()
    except CoopAPIError as e:
        logger.error("Coop API error in get_eligible_for_points: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_eligible_for_points")
        raise ToolError("An unexpected error occurred in get_eligible_for_points")


@mcp.tool(
    name="get_consumption",
    description=("Get the authenticated user's consumption summary. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_consumption() -> dict[str, Any]:
    try:
        return await service.get_consumption()
    except CoopAPIError as e:
        logger.error("Coop API error in get_consumption: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_consumption")
        raise ToolError("An unexpected error occurred in get_consumption")


@mcp.tool(
    name="get_voucher_details",
    description=("Get voucher/offer details by voucher code. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_voucher_details(code: str) -> dict[str, Any]:
    try:
        return await service.get_voucher_details(code)
    except CoopAPIError as e:
        logger.error("Coop API error in get_voucher_details: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_voucher_details")
        raise ToolError("An unexpected error occurred in get_voucher_details")


@mcp.tool(
    name="get_point_withdrawals",
    description=("Get point withdrawal/usage transactions. Use either a date range (from_date/to_date) or year+month. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_point_withdrawals(from_date: str | None = None, to_date: str | None = None, year: int | None = None, month: int | None = None, page: int = 0, size: int = 5) -> dict[str, Any]:
    try:
        return await service.get_point_withdrawals(from_date=from_date, to_date=to_date, year=year, month=month, page=page, size=size)
    except CoopAPIError as e:
        logger.error("Coop API error in get_point_withdrawals: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_point_withdrawals")
        raise ToolError("An unexpected error occurred in get_point_withdrawals")


@mcp.tool(
    name="add_household_member",
    description=("Add a household member by Swedish personal identity number (social_security_number). Requires session cookie authentication."),
)
@safe_mcp_tool
async def add_household_member(social_security_number: str) -> dict[str, Any]:
    try:
        return await service.add_household_member(social_security_number)
    except CoopAPIError as e:
        logger.error("Coop API error in add_household_member: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in add_household_member")
        raise ToolError("An unexpected error occurred in add_household_member")


@mcp.tool(
    name="get_favorite_products",
    description=("List favorite products. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_favorite_products() -> dict[str, Any]:
    try:
        return await service.get_favorite_products()
    except CoopAPIError as e:
        logger.error("Coop API error in get_favorite_products: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_favorite_products")
        raise ToolError("An unexpected error occurred in get_favorite_products")


@mcp.tool(
    name="add_favorite_product",
    description=("Add a favorite product by product id. Requires session cookie authentication."),
)
@safe_mcp_tool
async def add_favorite_product(product_id: str | int) -> dict[str, Any]:
    try:
        return await service.add_favorite_product(product_id)
    except CoopAPIError as e:
        logger.error("Coop API error in add_favorite_product: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in add_favorite_product")
        raise ToolError("An unexpected error occurred in add_favorite_product")


@mcp.tool(
    name="remove_favorite_product",
    description=("Remove a favorite product by product id. Requires session cookie authentication."),
)
@safe_mcp_tool
async def remove_favorite_product(product_id: str | int) -> dict[str, Any]:
    try:
        return await service.remove_favorite_product(product_id)
    except CoopAPIError as e:
        logger.error("Coop API error in remove_favorite_product: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in remove_favorite_product")
        raise ToolError("An unexpected error occurred in remove_favorite_product")


@mcp.tool(
    name="get_customer_data",
    description=(
        "Get the authenticated customer's own record (digital/customers): addresses (email + "
        "physical), engagements incl. MEMBERSHIP (consumer association name/code), HOUSEHOLD, "
        "account status and created date. Adds a derived `membership` summary "
        "{association_name, association_code, association_number, member_since (engagement "
        "validFrom), status}. socialSecurityNumber is always redacted. Requires session cookie authentication."
    ),
)
@safe_mcp_tool
async def get_customer_data() -> dict[str, Any]:
    try:
        return await service.get_customer_data()
    except CoopAPIError as e:
        logger.error("Coop API error in get_customer_data: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_customer_data")
        raise ToolError("An unexpected error occurred in get_customer_data")


@mcp.tool(
    name="get_smart_shopping_list",
    description=("Get one smart shopping list by id. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_smart_shopping_list(list_id: str | int) -> dict[str, Any]:
    try:
        return await service.get_smart_shopping_list(list_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_smart_shopping_list: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_smart_shopping_list")
        raise ToolError("An unexpected error occurred in get_smart_shopping_list")


@mcp.tool(
    name="get_suggested_list",
    description=("Get the suggested smart shopping list. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_suggested_list() -> dict[str, Any]:
    try:
        return await service.get_suggested_list()
    except CoopAPIError as e:
        logger.error("Coop API error in get_suggested_list: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_suggested_list")
        raise ToolError("An unexpected error occurred in get_suggested_list")


@mcp.tool(
    name="save_suggested_list",
    description=(
        "Save a suggested list with a name and product rows ({name, placement, quantity?, unit?, "
        "externalIngredientId?}). Null-valued keys (e.g. id:null from get_suggested_list "
        "passthrough) are stripped — upstream rejects or drops such rows. Errors if nothing "
        "usable remains or upstream saves an empty list. Requires session cookie authentication."
    ),
)
@safe_mcp_tool
async def save_suggested_list(name: str, products: list[dict[str, Any]]) -> dict[str, Any]:
    try:
        return await service.save_suggested_list(name, products)
    except CoopAPIError as e:
        logger.error("Coop API error in save_suggested_list: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in save_suggested_list")
        raise ToolError("An unexpected error occurred in save_suggested_list")


@mcp.tool(
    name="search_ingredients",
    description=("Search ingredient suggestions by name. Requires session cookie authentication."),
)
@safe_mcp_tool
async def search_ingredients(name: str) -> dict[str, Any]:
    try:
        return await service.search_ingredients(name)
    except CoopAPIError as e:
        logger.error("Coop API error in search_ingredients: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in search_ingredients")
        raise ToolError("An unexpected error occurred in search_ingredients")


@mcp.tool(
    name="get_grouped_recommendations",
    description=("Get grouped product recommendations personalized for the user. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_grouped_recommendations(amount: int = 150) -> dict[str, Any]:
    try:
        return await service.get_grouped_recommendations(amount=amount)
    except CoopAPIError as e:
        logger.error("Coop API error in get_grouped_recommendations: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_grouped_recommendations")
        raise ToolError("An unexpected error occurred in get_grouped_recommendations")


@mcp.tool(
    name="add_recipe_to_smart_list",
    description=(
        "Add a recipe (with optional ingredient product rows) to a smart shopping list. "
        "`ingredients` is a ProductRequest[] list ({name, quantity?, unit?, placement?, "
        "externalIngredientId?}); omit it to add the recipe with no rows (sent as []). "
        "Requires session cookie authentication."
    ),
)
@safe_mcp_tool
async def add_recipe_to_smart_list(list_id: str | int, recipe_id: str | int, ingredients: Any = None) -> dict[str, Any]:
    try:
        return await service.add_recipe_to_smart_list(list_id, recipe_id, ingredients)
    except CoopAPIError as e:
        logger.error("Coop API error in add_recipe_to_smart_list: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in add_recipe_to_smart_list")
        raise ToolError("An unexpected error occurred in add_recipe_to_smart_list")


@mcp.tool(
    name="add_recipe_to_shopping_list",
    description=(
        "Add a recipe to a regular (non-smart) Coop shopping list via "
        "POST /digital/shoppinglist/{list_id}/recipe/{recipe_id}. "
        "Omit ingredients to add the full recipe (the public recipe detail is fetched and expanded into product rows). "
        "Pass a non-empty list/dict of ProductRequest rows to add a subset or override values. "
        "Pass `servings` (e.g. 3) to add the recipe scaled to that many servings instead of the "
        "original portions — scalable ingredients are scaled, non-scalable staples (salt, oil, water, "
        "pans) keep their original amounts; explicit `ingredients` takes precedence over `servings`. "
        "Verifies by re-reading the list before returning success. Requires session cookie authentication."
    ),
)
@safe_mcp_tool
async def add_recipe_to_shopping_list(
    shopping_list_id: str | int,
    recipe_id: str | int,
    ingredients: Any = None,
    servings: int | None = None,
) -> dict[str, Any]:
    try:
        return await service.add_recipe_to_shopping_list(
            shopping_list_id=shopping_list_id,
            recipe_id=recipe_id,
            ingredients=ingredients,
            servings=servings,
        )
    except CoopAPIError as e:
        logger.error("Coop API error in add_recipe_to_shopping_list: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in add_recipe_to_shopping_list")
        raise ToolError("An unexpected error occurred while adding the recipe to the shopping list")


@mcp.tool(
    name="remove_recipe_from_smart_list",
    description=("Remove a recipe from a smart shopping list. Requires session cookie authentication."),
)
@safe_mcp_tool
async def remove_recipe_from_smart_list(list_id: str | int, recipe_id: str | int) -> dict[str, Any]:
    try:
        return await service.remove_recipe_from_smart_list(list_id, recipe_id)
    except CoopAPIError as e:
        logger.error("Coop API error in remove_recipe_from_smart_list: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in remove_recipe_from_smart_list")
        raise ToolError("An unexpected error occurred in remove_recipe_from_smart_list")


# ============================================================
# STORE TOOLS (EXTENDED)
# ============================================================


@mcp.tool(
    name="get_stores_by_ids",
    description=("Get store details by ids: 6-digit ledgers (e.g. 182300) and internal store ids (e.g. 517) both work. Public endpoint."),
)
@safe_mcp_tool
async def get_stores_by_ids(store_ids: list[str | int]) -> dict[str, Any]:
    try:
        return await service.get_stores_by_ids(store_ids)
    except CoopAPIError as e:
        logger.error("Coop API error in get_stores_by_ids: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_stores_by_ids")
        raise ToolError("An unexpected error occurred in get_stores_by_ids")


@mcp.tool(
    name="add_favorite_store",
    description=("Add a store (6-digit ledger id) to favorite stores. Requires session cookie authentication."),
)
@safe_mcp_tool
async def add_favorite_store(ledger_id: str | int) -> dict[str, Any]:
    try:
        return await service.add_favorite_store(ledger_id)
    except CoopAPIError as e:
        logger.error("Coop API error in add_favorite_store: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in add_favorite_store")
        raise ToolError("An unexpected error occurred in add_favorite_store")


@mcp.tool(
    name="remove_favorite_store",
    description=("Remove a favorite store by 6-digit ledger id. Requires session cookie authentication."),
)
@safe_mcp_tool
async def remove_favorite_store(ledger_id: str | int) -> dict[str, Any]:
    try:
        return await service.remove_favorite_store(ledger_id)
    except CoopAPIError as e:
        logger.error("Coop API error in remove_favorite_store: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in remove_favorite_store")
        raise ToolError("An unexpected error occurred in remove_favorite_store")


@mcp.tool(
    name="get_store_sub_pages",
    description=("Get sub-pages (store content pages) for a 6-digit ledger id. Public endpoint, no authentication required."),
)
@safe_mcp_tool
async def get_store_sub_pages(ledger_id: str | int) -> dict[str, Any]:
    try:
        return await service.get_store_sub_pages(ledger_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_store_sub_pages: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_store_sub_pages")
        raise ToolError("An unexpected error occurred in get_store_sub_pages")


@mcp.tool(
    name="get_store_campaign_page",
    description=("Get a store campaign page by name. Returns {} when it does not exist. Public endpoint, no authentication required."),
)
@safe_mcp_tool
async def get_store_campaign_page(name: str) -> dict[str, Any]:
    try:
        return await service.get_store_campaign_page(name)
    except CoopAPIError as e:
        logger.error("Coop API error in get_store_campaign_page: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_store_campaign_page")
        raise ToolError("An unexpected error occurred in get_store_campaign_page")


# ============================================================
# PERSONALIZATION SEARCH
# ============================================================


@mcp.tool(
    name="search_products",
    description=("Search Coop products. store_id defaults to online store 253000 (upstream 404s without a store); physical-store ledgers return 0 hits. Public endpoint."),
)
@safe_mcp_tool
async def search_products(query: str, store_id: str | int | None = "253000", page: int = 0, take: int = 20, quick_search: bool = False) -> dict[str, Any]:
    try:
        return await service.search_products(query, store_id=store_id, page=page, take=take, quick_search=quick_search)
    except CoopAPIError as e:
        logger.error("Coop API error in search_products: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in search_products")
        raise ToolError("An unexpected error occurred in search_products")


@mcp.tool(
    name="search_stores_query",
    description=("Search stores by free-text query. Public endpoint, no authentication required."),
)
@safe_mcp_tool
async def search_stores_query(query: str, take: int = 4) -> dict[str, Any]:
    try:
        return await service.search_stores_query(query, take=take)
    except CoopAPIError as e:
        logger.error("Coop API error in search_stores_query: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in search_stores_query")
        raise ToolError("An unexpected error occurred in search_stores_query")


@mcp.tool(
    name="search_entities",
    description=(
        "Search Coop entities by query. KNOWN UPSTREAM BUG (verified live 2026-12-14): query is ignored and unfiltered Tabasco results return for every query. store_id defaults to online store 253000. Public endpoint."
    ),
)
@safe_mcp_tool
async def search_entities(query: str, store_id: str | int | None = "253000", take: int = 20, page: int = 0) -> dict[str, Any]:
    try:
        return await service.search_entities(query, store_id=store_id, take=take, page=page)
    except CoopAPIError as e:
        logger.error("Coop API error in search_entities: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in search_entities")
        raise ToolError("An unexpected error occurred in search_entities")


@mcp.tool(
    name="search_entities_by_id",
    description=("Look up entities by a list of ids. Optional store_id scopes it. Public endpoint, no authentication required."),
)
@safe_mcp_tool
async def search_entities_by_id(ids: list[str | int], store_id: str | int | None = None) -> dict[str, Any]:
    try:
        return await service.search_entities_by_id(ids, store_id=store_id)
    except CoopAPIError as e:
        logger.error("Coop API error in search_entities_by_id: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in search_entities_by_id")
        raise ToolError("An unexpected error occurred in search_entities_by_id")


@mcp.tool(
    name="search_pointshop_by_id",
    description=("Look up pointshop entities by a list of ids. Public endpoint, no authentication required. store_id defaults to online store 253000 (upstream 404s without api-version/store params)."),
)
@safe_mcp_tool
async def search_pointshop_by_id(ids: list[str | int], store_id: str | int | None = None) -> dict[str, Any]:
    try:
        return await service.search_pointshop_by_id(ids, store_id=store_id)
    except CoopAPIError as e:
        logger.error("Coop API error in search_pointshop_by_id: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in search_pointshop_by_id")
        raise ToolError("An unexpected error occurred in search_pointshop_by_id")


@mcp.tool(
    name="search_pointshop",
    description=("Search the Coop pointshop (spend-points products). Public endpoint, no authentication required."),
)
@safe_mcp_tool
async def search_pointshop(query: str = "", take: int = 20, page: int = 0) -> dict[str, Any]:
    try:
        return await service.search_pointshop(query, take=take, page=page)
    except CoopAPIError as e:
        logger.error("Coop API error in search_pointshop: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in search_pointshop")
        raise ToolError("An unexpected error occurred in search_pointshop")


@mcp.tool(
    name="autocomplete",
    description=("Get search autocomplete suggestions for a query. Public endpoint, no authentication required."),
)
@safe_mcp_tool
async def autocomplete(query: str, take: int = 5) -> dict[str, Any]:
    try:
        return await service.autocomplete(query, take=take)
    except CoopAPIError as e:
        logger.error("Coop API error in autocomplete: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in autocomplete")
        raise ToolError("An unexpected error occurred in autocomplete")


@mcp.tool(
    name="get_related_products",
    description=("Get products related to one product id. Defaults to online store 253000 (upstream 404s without store). Public endpoint."),
)
@safe_mcp_tool
async def get_related_products(product_id: str | int, take: int = 10, store_id: str | int | None = None) -> dict[str, Any]:
    try:
        return await service.get_related_products(product_id, take=take, store_id=store_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_related_products: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_related_products")
        raise ToolError("An unexpected error occurred in get_related_products")


@mcp.tool(
    name="get_related_products_multiple",
    description=("Get products related to multiple product ids. Public endpoint, no authentication required."),
)
@safe_mcp_tool
async def get_related_products_multiple(product_ids: list[str | int], take: int = 10, store_id: str | int | None = None) -> dict[str, Any]:
    try:
        return await service.get_related_products_multiple(product_ids, take=take, store_id=store_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_related_products_multiple: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_related_products_multiple")
        raise ToolError("An unexpected error occurred in get_related_products_multiple")


@mcp.tool(
    name="get_product_promotions",
    description=(
        "Get product promotions. Upstream IGNORES the request body (live-verified: every body "
        "returns the same unfiltered list), so to ask for specific products pass "
        '{"eans": ["7300156596833"]} (or ids / entity.id) — results are then filtered '
        "client-side to those EANs over a wider first page. Without EANs, returns the general "
        "promotion list (resultsOptions.take honoured). Optional store_id scopes it. Public "
        "endpoint, no authentication required."
    ),
)
@safe_mcp_tool
async def get_product_promotions(body: dict[str, Any], store_id: str | int | None = None) -> dict[str, Any]:
    try:
        return await service.get_product_promotions(body, store_id=store_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_product_promotions: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_product_promotions")
        raise ToolError("An unexpected error occurred in get_product_promotions")


@mcp.tool(
    name="get_popular_recommendations",
    description=("Get popular product recommendations. Defaults to online store 253000 (upstream 400s without store); physical-store ledgers return empty. Public endpoint."),
)
@safe_mcp_tool
async def get_popular_recommendations(store_id: str | int | None = "253000", take: int = 20) -> dict[str, Any]:
    try:
        return await service.get_popular_recommendations(store_id=store_id, take=take)
    except CoopAPIError as e:
        logger.error("Coop API error in get_popular_recommendations: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_popular_recommendations")
        raise ToolError("An unexpected error occurred in get_popular_recommendations")


@mcp.tool(
    name="get_basket_recommendations",
    description=(
        '"Get \'completes your basket\' recommendations. Body shape (verified live): '
        '{"basket": [{"type": "Product", "id": "<product id>"}], "resultsOptions": {"skip": 0, "take": 5}}.'
        ' store_id should be an online store (default via service callers / 253000). Public endpoint.'
    ),
)
@safe_mcp_tool
async def get_basket_recommendations(body: dict[str, Any], store_id: str | int | None = "253000") -> dict[str, Any]:
    try:
        return await service.get_basket_recommendations(body, store_id=store_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_basket_recommendations: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_basket_recommendations")
        raise ToolError("An unexpected error occurred in get_basket_recommendations")


@mcp.tool(
    name="get_complementary_recommendations",
    description=(
        '"Get complementary-product recommendations. Body shape (verified live): '
        '{"entity": {"type": "Product", "id": "<product id>"}, "resultsOptions": {"skip": 0, "take": 5}}.'
        ' store_id should be an online store. Public endpoint.'
    ),
)
@safe_mcp_tool
async def get_complementary_recommendations(body: dict[str, Any], store_id: str | int | None = "253000") -> dict[str, Any]:
    try:
        return await service.get_complementary_recommendations(body, store_id=store_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_complementary_recommendations: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_complementary_recommendations")
        raise ToolError("An unexpected error occurred in get_complementary_recommendations")


@mcp.tool(
    name="get_recent_recommendations",
    description=("Get recently viewed/bought product recommendations. Public (no cookie); defaults to online store 253000 (upstream 400s without store) and legitimately returns empty without a Loop54 session."),
)
@safe_mcp_tool
async def get_recent_recommendations(behavior_type: str | None = None, page: int = 0, take: int = 20, store_id: str | int | None = None) -> dict[str, Any]:
    try:
        return await service.get_recent_recommendations(behavior_type=behavior_type, page=page, take=take, store_id=store_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_recent_recommendations: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_recent_recommendations")
        raise ToolError("An unexpected error occurred in get_recent_recommendations")


@mcp.tool(
    name="get_recent_recipe_recommendations",
    description=("Get recently viewed recipe recommendations. Public endpoint (no cookie); sends api-version upstream (required, else 404). Legitimately returns empty without a Loop54 session."),
)
@safe_mcp_tool
async def get_recent_recipe_recommendations(take: int = 20, page: int = 0, behavior_type: str | None = None) -> dict[str, Any]:
    try:
        return await service.get_recent_recipe_recommendations(take=take, page=page, behavior_type=behavior_type)
    except CoopAPIError as e:
        logger.error("Coop API error in get_recent_recipe_recommendations: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_recent_recipe_recommendations")
        raise ToolError("An unexpected error occurred in get_recent_recipe_recommendations")


@mcp.tool(
    name="get_article_sustainability",
    description=("Get sustainability data for an article/product id. Public endpoint, no authentication required."),
)
@safe_mcp_tool
async def get_article_sustainability(article_id: str | int) -> dict[str, Any]:
    try:
        return await service.get_article_sustainability(article_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_article_sustainability: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_article_sustainability")
        raise ToolError("An unexpected error occurred in get_article_sustainability")


# ============================================================
# RECIPE EXTRAS
# ============================================================


@mcp.tool(
    name="get_recipe_rating",
    description=(
        "Get the public rating for a recipe (average rating + vote count). The dedicated rating route 404s upstream, so the values are served from the recipe detail payload. Public endpoint, no authentication required."
    ),
)
@safe_mcp_tool
async def get_recipe_rating(recipe_id: str | int) -> dict[str, Any]:
    try:
        return await service.get_recipe_rating(recipe_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_rating: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_recipe_rating")
        raise ToolError("An unexpected error occurred in get_recipe_rating")


@mcp.tool(
    name="get_my_recipe_rating",
    description=(
        'Get the authenticated user\'s own rating for a recipe. Returns {"rating": null, '
        '"exists": false} when the user has not rated it (upstream 404 is a legitimate empty '
        "answer, not an error). Requires session cookie authentication."
    ),
)
@safe_mcp_tool
async def get_my_recipe_rating(recipe_id: str | int) -> dict[str, Any]:
    try:
        return await service.get_my_recipe_rating(recipe_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_my_recipe_rating: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_my_recipe_rating")
        raise ToolError("An unexpected error occurred in get_my_recipe_rating")


@mcp.tool(
    name="rate_recipe",
    description=("Rate a recipe (1-5). Requires session cookie authentication."),
)
@safe_mcp_tool
async def rate_recipe(recipe_id: str | int, rating: int) -> dict[str, Any]:
    try:
        return await service.rate_recipe(recipe_id, rating)
    except CoopAPIError as e:
        logger.error("Coop API error in rate_recipe: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in rate_recipe")
        raise ToolError("An unexpected error occurred in rate_recipe")


@mcp.tool(
    name="get_recipe_comments",
    description=("Get comments for a recipe. Public endpoint, no authentication required."),
)
@safe_mcp_tool
async def get_recipe_comments(recipe_id: str | int) -> dict[str, Any]:
    try:
        return await service.get_recipe_comments(recipe_id)
    except CoopAPIError as e:
        logger.error("Coop API error in get_recipe_comments: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_recipe_comments")
        raise ToolError("An unexpected error occurred in get_recipe_comments")


@mcp.tool(
    name="save_recipe_comment",
    description=("Save a comment on a recipe under an author name. Requires session cookie authentication."),
)
@safe_mcp_tool
async def save_recipe_comment(recipe_id: str | int, author_name: str, comment: str) -> dict[str, Any]:
    try:
        return await service.save_recipe_comment(recipe_id, author_name, comment)
    except CoopAPIError as e:
        logger.error("Coop API error in save_recipe_comment: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in save_recipe_comment")
        raise ToolError("An unexpected error occurred in save_recipe_comment")


@mcp.tool(
    name="get_favorite_recipes",
    description=("Get the authenticated user's favorite recipes. Requires session cookie authentication."),
)
@safe_mcp_tool
async def get_favorite_recipes() -> dict[str, Any]:
    try:
        return await service.get_favorite_recipes()
    except CoopAPIError as e:
        logger.error("Coop API error in get_favorite_recipes: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in get_favorite_recipes")
        raise ToolError("An unexpected error occurred in get_favorite_recipes")


@mcp.tool(
    name="remove_favorite_recipe",
    description=("Remove a favorite recipe. Requires session cookie authentication."),
)
@safe_mcp_tool
async def remove_favorite_recipe(recipe_id: str | int) -> dict[str, Any]:
    try:
        return await service.remove_favorite_recipe(recipe_id)
    except CoopAPIError as e:
        logger.error("Coop API error in remove_favorite_recipe: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in remove_favorite_recipe")
        raise ToolError("An unexpected error occurred in remove_favorite_recipe")


@mcp.tool(
    name="search_recipes_by_ean",
    description=("Search recipes by product EAN barcode(s). Request body is forwarded verbatim. Requires session cookie authentication."),
)
@safe_mcp_tool
async def search_recipes_by_ean(eans: Any) -> dict[str, Any]:
    try:
        return await service.search_recipes_by_ean(eans)
    except CoopAPIError as e:
        logger.error("Coop API error in search_recipes_by_ean: %s", e)
        raise ToolError(str(e))
    except Exception:
        logger.exception("Unexpected error in search_recipes_by_ean")
        raise ToolError("An unexpected error occurred in search_recipes_by_ean")


# For backward compatibility - expose the mcp instance
__all__ = ["mcp", "create_server"]

@mcp.tool(name="get_user_profile", description="Retrieves current user's profile data. Replaces get_profile and get_current_user.")
@safe_mcp_tool
async def get_user_profile() -> dict:
    try:
        profile = await service.get_profile()
        current = await service.get_current_user()
        return {"profile": profile, "current_user": current}
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to get user profile: {e}")



@mcp.tool(name="update_user_profile", description="Modifies user profile. Replaces update_profile and create_default_profile. If profile does not exist, creates it.")
@safe_mcp_tool
async def update_user_profile(display_name: Optional[str] = None, email: Optional[str] = None, phone: Optional[str] = None, address: Optional[str] = None, create_if_missing: bool = False) -> dict:
    try:
        payload = {}
        if display_name is not None:
            payload["display_name"] = display_name
        if email is not None:
            payload["email"] = email
        if phone is not None:
            payload["phone"] = phone
        if address is not None:
            payload["address"] = address
        if create_if_missing:
            result = await service.create_default_profile()
        else:
            result = await service.update_profile(payload=payload)
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to update user profile: {e}")



@mcp.tool(name="get_points_transactions", description="Unified transaction history. Replaces get_point_transactions and get_bonus_transactions.")
@safe_mcp_tool
async def get_points_transactions(page: int = 0, size: int = 50) -> dict:
    try:
        points = await service.get_point_transactions(page=page, size=size)
        bonus = await service.get_bonus_transactions(page=page, size=size)
        return {"point_transactions": points, "bonus_transactions": bonus}
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to get points transactions: {e}")



@mcp.tool(name="get_loyalty_details", description="Includes points matrix, expiring points, and monthly earnings. Replaces get_points_matrix, get_expiring_points, and get_monthly_earnings.")
@safe_mcp_tool
async def get_loyalty_details(year: int, month: int | None = None) -> dict:
    try:
        matrix = await service.get_points_matrix()
        expiring = await service.get_expiring_points(year=year)
        if month is not None:
            earnings = await service.get_monthly_earnings(year=year, month=month)
        else:
            earnings = await service.get_monthly_earnings(year=year, month=1)
        return {"points_matrix": matrix, "expiring_points": expiring, "monthly_earnings": earnings}
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to get loyalty details: {e}")



@mcp.tool(name="manage_shopping_list", description="Unified CRUD for shopping lists. Action: 'create', 'delete', or 'rename'. Replaces create_shopping_list, delete_shopping_list, and rename_smart_shopping_list.")
@safe_mcp_tool
async def manage_shopping_list(action: str, list_id: Optional[str] = None, name: Optional[str] = None) -> dict:
    try:
        if action == "create":
            if not name:
                raise ToolError("name is required for create action")
            result = await service.create_shopping_list(name=name)
        elif action == "delete":
            if not list_id:
                raise ToolError("list_id is required for delete action")
            result = await service.delete_shopping_list(shopping_list_id=list_id)
        elif action == "rename":
            if not list_id or not name:
                raise ToolError("list_id and name are required for rename action")
            result = await service.rename_smart_shopping_list(list_id=list_id, name=name)
        else:
            raise ToolError(f"Unknown action: {action}")
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to manage shopping list: {e}")



@mcp.tool(name="manage_list_item", description="Handles items across list types. Action: 'add', 'update', 'delete', or 'toggle'. Replaces add_shopping_list_item, update_shopping_list_item, delete_shopping_list_item, and toggle_shopping_list_item.")
@safe_mcp_tool
async def manage_list_item(action: str, list_id: str, item_id: Optional[str] = None, product_name: Optional[str] = None, quantity: Optional[float] = None, checked: Optional[bool] = None) -> dict:
    try:
        if action == "add":
            if not product_name:
                raise ToolError("product_name is required for add action")
            result = await service.add_shopping_list_item(shopping_list_id=list_id, name=product_name, quantity=quantity)
        elif action == "update":
            if not item_id:
                raise ToolError("item_id is required for update action")
            result = await service.update_shopping_list_item(shopping_list_id=list_id, product_id=item_id, name=product_name, quantity=quantity)
        elif action == "delete":
            if not item_id:
                raise ToolError("item_id is required for delete action")
            result = await service.delete_shopping_list_item(shopping_list_id=list_id, product_id=item_id)
        elif action == "toggle":
            if item_id is None or checked is None:
                raise ToolError("item_id and checked are required for toggle action")
            result = await service.toggle_shopping_list_item(shopping_list_id=list_id, product_id=item_id, is_checked=checked)
        else:
            raise ToolError(f"Unknown action: {action}")
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to manage list item: {e}")



@mcp.tool(name="get_offers", description="Combined personal and store offers with offer_type parameter. Replaces get_personal_offers and get_store_offers.")
@safe_mcp_tool
async def get_offers(offer_type: str = "personal") -> dict:
    try:
        if offer_type == "store":
            result = await service.get_store_offers()
        else:
            result = await service.get_personal_offers()
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to get offers: {e}")



@mcp.tool(name="add_offer_to_list", description="Unified addition of an offer to any list type. Replaces add_offer_to_shopping_list.")
@safe_mcp_tool
async def add_offer_to_list(offer_id: str, list_id: str) -> dict:
    try:
        result = await service.add_offer_to_shopping_list(shopping_list_id=list_id, offer=offer_id)
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to add offer to list: {e}")



@mcp.tool(name="update_recipe_comment", description="Updates an existing recipe comment.")
@safe_mcp_tool
async def update_recipe_comment(comment_id: str, content: str) -> dict:
    try:
        result = await service.update_recipe_comment(comment_id=comment_id, content=content)
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to update recipe comment: {e}")



@mcp.tool(name="delete_recipe_comment", description="Deletes a recipe comment.")
@safe_mcp_tool
async def delete_recipe_comment(comment_id: str) -> dict:
    try:
        result = await service.delete_recipe_comment(comment_id=comment_id)
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to delete recipe comment: {e}")



@mcp.tool(name="add_favorite_recipe", description="Saves a recipe to favorites. Replaces save_favorite_recipe.")
@safe_mcp_tool
async def add_favorite_recipe(recipe_id: str) -> dict:
    try:
        result = await service.save_favorite_recipe(recipe_id=recipe_id)
        return result
    except CoopAPIError as e:
        raise ToolError(str(e))
    except Exception as e:
        raise ToolError(f"Failed to add favorite recipe: {e}")


