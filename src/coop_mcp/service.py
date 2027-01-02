"""Service layer: business logic for the MCP tools."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from coop_api.exceptions import CoopAPIError

from .coop_api import CoopAsyncClient
from .ingredient_parser import (
    ParsedIngredient,
    format_quantity,
    ingredient_to_dict,
    parse_ingredients,
)
from .ingredient_parser import (
    scale_ingredients as scale_parsed_ingredients,
)
from .security import is_allowed_coop_url, safe_coop_url

logger = logging.getLogger(__name__)


def _log_safe(value: Any) -> str:
    """Bounded, single-line rendering for logs (prevents log forging).

    Strips *all* C0/C1 control characters (not just CR/LF), DEL, tab and
    bidi/zero-width format characters, then encodes any remaining
    non-printable unicode as ``\\xNN``/``\\uNNNN`` so the log line can never
    forge entries or smuggle terminal escapes.
    """
    import unicodedata

    text = unicodedata.normalize("NFKC", str(value))[:200]
    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        cat = unicodedata.category(ch)
        if cp < 0x20 or cp == 0x7F or 0x80 <= cp <= 0x9F or cat.startswith("C") or cat == "Cf":
            if ch in "\r\n\t":
                out.append(" ")
            elif ch.isprintable():
                out.append(ch)
            else:
                out.append(f"\\x{cp:02x}" if cp <= 0xFF else f"\\u{cp:04x}")
        elif not ch.isprintable():
            out.append(f"\\x{cp:02x}" if cp <= 0xFF else f"\\u{cp:04x}")
        else:
            out.append(ch)
    return "".join(out)[:200]


def _safe_error(exc: Exception) -> str:
    """Return a client-safe error message that never leaks internals.

    Used when surfacing errors to MCP clients: raw exception strings can
    contain stack traces, file paths, SQL details, or upstream response
    bodies that include cookies/tokens. We log the full exception
    server-side and return a generic message to the client.
    """
    logger.exception("MCP tool error: %s", _log_safe(exc))
    return "An internal error occurred while processing your request"


def _validated_recipe_id(recipe_id: Any) -> int | str:
    """Reject ids that could break the upstream URL or need quoting (path traversal / CRLF / commas)."""
    text = str(recipe_id).strip()
    if not text or not text.isdigit():
        raise ValueError(f"Invalid recipe id: {_log_safe(recipe_id)!r}")
    return int(text)


def parse_servings(value: int | float | str | None) -> int:
    """Parse servings value to integer.

    Accepts:
        - int/float: used directly
        - str containing a number: extracts first number (e.g., "4 portioner" -> 4)
        - None or invalid: raises ValueError

    Args:
        value: The servings value from the recipe API

    Returns:
        Integer number of servings

    Raises:
        ValueError: If value cannot be parsed to a positive integer
    """
    if value is None:
        raise ValueError("Servings value is missing")

    if isinstance(value, (int, float)):
        if value <= 0:
            raise ValueError(f"Servings must be positive, got {value}")
        return int(value)

    if isinstance(value, str):
        value = value.strip()
        if not value:
            raise ValueError("Servings value is empty")

        # Extract first number from string (handles "4 portioner", "10 stycken", "Ca 6 portioner")
        match = re.search(r"(\d+(?:[.,]\d+)?)", value.replace(",", "."))
        if match:
            try:
                parsed = float(match.group(1))
                if parsed <= 0:
                    raise ValueError(f"Servings must be positive, got {parsed}")
                return int(parsed)
            except ValueError:
                pass

    raise ValueError(f"Could not parse servings from: {value!r}")


def get_client() -> "CoopAsyncClient":
    """Get the Coop client for the *current authenticated user* (per-request isolation).

    The client is bound to the current async context by the auth middleware
    (security.py). Each user gets their own CoopAsyncClient with their own
    decrypted session cookie — User A can never send User B's cookie to Coop.
    """
    from .auth import get_current_client

    client = get_current_client()
    if client is not None:
        return client  # type: ignore[no-any-return]

    # Fallback for tests / non-request contexts that inject a shared client.
    from .mcp_server import mcp

    fallback = getattr(mcp, "coop_client", None)
    if fallback is not None:
        return fallback  # type: ignore[no-any-return]

    raise RuntimeError(
        "No Coop client bound to current request — missing MCP-API-Key "
        "authentication. Clients must send header MCP-API-Key: <user_key>."
    )


def _plain(obj: Any, *, keep_raw: bool = True) -> dict[str, Any]:
    """Dataclass/model/dict -> plain dict; merge nested ``raw`` underneath.

    keep_raw=False drops the duplicated upstream payload (search passthroughs):
    parsed fields already carry the data, and ``raw`` doubles wire size.
    """
    if obj is None:
        return {}
    if hasattr(obj, "model_dump"):
        data = obj.model_dump()
    elif hasattr(obj, "to_dict"):
        data = obj.to_dict()
    elif isinstance(obj, dict):
        data = obj
    else:
        return {}
    if not isinstance(data, dict):
        return {}
    if not keep_raw:
        return {k: v for k, v in data.items() if k != "raw"}
    raw = data.get("raw")
    if isinstance(raw, dict) and raw:
        merged = dict(raw)
        parsed = {k: v for k, v in data.items() if k != "raw" and v is not None and v != ""}
        merged.update(parsed)
        # Drop camelCase duplicates of already-present snake_case fields
        for k in list(merged.keys()):
            snake = _snake_key(k)
            if k != snake and snake in merged:
                merged.pop(k, None)
        return merged
    return data


def _get(obj: Any, *keys: str) -> Any:
    """First non-None value from dict/attr (preserves 0/False/"")."""
    plain = _plain(obj) if not isinstance(obj, dict) else obj
    for k in keys:
        if isinstance(plain, dict) and plain.get(k) is not None:
            return plain[k]
    for k in keys:
        val = getattr(obj, k, None)
        if val is not None:
            instanceof = val
            return instanceof
    return None


def _detail_ingredients(detail_dict: dict[str, Any]) -> list[Any]:
    ings = detail_dict.get("ingredients")
    if ings:
        return list(ings)
    parts = detail_dict.get("recipePart") or detail_dict.get("parts") or []
    out: list[Any] = []
    for part in parts:
        if isinstance(part, dict):
            out.extend(part.get("ingredients") or [])
        else:
            out.extend(getattr(part, "ingredients", []) or [])
    return out


def _original_servings(detail_dict: dict[str, Any]) -> int:
    """Servings live in yieldValue when numberOfServings is null (real API)."""
    for key in ("servings", "numberOfServings", "yieldValue", "yield_value"):
        val = detail_dict.get(key)
        if val is not None and val != "" and val != 0 and val != 0.0:
            try:
                return parse_servings(val)
            except ValueError:
                continue
    raise ValueError("Could not determine original servings: Coop recipe has no usable servings/numberOfServings/yieldValue value")


async def _fetch_detail(recipe_id: Any = None, url: str | None = None) -> dict[str, Any]:
    if recipe_id is not None and url is not None:
        raise ValueError("Provide exactly one of recipe_id or url, not both")
    client = get_client()
    if recipe_id is not None:
        return _plain(await client.get_recipe_by_id(_validated_recipe_id(recipe_id)))
    if url is not None:
        if not is_allowed_coop_url(url):
            raise CoopAPIError("URL must be a valid Coop recipe URL")
        match = re.search(r"/recept/(\d+)", url) or re.search(r"/(\d+)(?:-|$)", url)
        if not match:
            raise CoopAPIError("Could not extract recipe ID from URL")
        return _plain(await client.get_recipe_by_id(int(match.group(1))))
    raise CoopAPIError("Either recipe_id or url must be provided")


def _recipe_id_from_url(url: str) -> int:
    if not is_allowed_coop_url(url):
        raise CoopAPIError(f"URL must be a valid Coop recipe URL: {_log_safe(url)}")
    match = re.search(r"/recept/(\d+)", url) or re.search(r"/(\d+)(?:-|$)", url)
    if not match:
        raise CoopAPIError(f"Could not extract recipe ID from URL: {_log_safe(url)}")
    return int(match.group(1))


# ============================================================
# RECIPE SERVICES
# ============================================================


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
    """Search recipes using the Coop API."""
    client = get_client()
    result = await client.search_recipes(
        query=query,
        category=category,
        meal_type=meal_type,
        difficulty=difficulty,
        max_time_minutes=max_time_minutes,
        min_rating=min_rating,
        special_diet=special_diet,
        limit=limit if limit is not None else 20,
        sort_by=sort_by,
        sort_direction=sort_direction,
        ingredients=ingredients,
        must=must,
        should=should,
        must_not=must_not,
        exclude_ids=exclude_ids,
    )
    return _normalize_search_response(result)


def _norm_store_name(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def _store_ledger_str(value: Any) -> str:
    """Ledger from a store item (int 75900 -> "075900"; id form works too)."""
    if isinstance(value, int) and value > 0:
        return str(value).zfill(6)
    text = str(value or "").strip()
    if text.isdigit():
        return text.zfill(6)
    match = re.search(r"(\d{4,6})\s*$", text)
    return match.group(1).zfill(6) if match else ""


async def resolve_store_ledger(
    store_name: str | None = None,
    store_ledger_account_number: str | int | None = None,
) -> str:
    """Resolve exactly one of a store name / 6-digit ledger to a 6-digit ledger string.

    A direct 6-digit ledger passes through without a search. A name is
    matched (case/whitespace-insensitive) against the public global-search
    stores section: exact normalized match first, then unambiguous partial
    (substring). Ambiguous or unmatched names raise ``ValueError`` listing
    what matched — a ledger is never guessed.
    """
    if store_name and store_ledger_account_number not in (None, ""):
        raise ValueError("Provide either store_name or store_ledger_account_number, not both")
    if store_ledger_account_number not in (None, ""):
        # Int ledgers lose the leading zero (75900 = "075900"); strings must be exactly six digits.
        if isinstance(store_ledger_account_number, int) and not isinstance(store_ledger_account_number, bool):
            ledger = str(store_ledger_account_number).zfill(6)
            if not (ledger.isdigit() and len(ledger) == 6):
                raise ValueError(f"store ledger account number must be six digits, got {store_ledger_account_number!r}")
            return ledger
        ledger = str(store_ledger_account_number).strip()
        if not (ledger.isdigit() and len(ledger) == 6):
            raise ValueError(f"store ledger account number must be six digits, got {store_ledger_account_number!r}")
        return ledger
    if not store_name or not str(store_name).strip():
        raise ValueError("Either store_name or store_ledger_account_number must be provided")

    client = get_client()
    needle = _norm_store_name(store_name)
    raw = await client.global_search(query=str(store_name).strip(), store="253000", stores_take=50, results_take=1, recipes_take=1, editorial_take=1, pointshop_take=1)
    section = ((raw or {}).get("storesResults") or {}).get("results") or {}
    stores: list[dict[str, Any]] = []
    for item in section.get("items") or []:
        if not isinstance(item, dict):
            continue
        ledger = _store_ledger_str(item.get("ledgerAccountNumber") or item.get("id"))
        if ledger:
            stores.append({"name": str(item.get("name") or ""), "ledger_account_number": ledger, "city": item.get("city"), "address": item.get("address")})
    exact = [s for s in stores if _norm_store_name(s["name"]) == needle]
    matches = exact or [s for s in stores if needle in _norm_store_name(s["name"])]
    # Dedupe by ledger (exact branch wins over partial duplicates).
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for s in matches:
        if s["ledger_account_number"] not in seen:
            seen.add(s["ledger_account_number"])
            unique.append(s)
    if len(unique) == 1:
        return str(unique[0]["ledger_account_number"])
    if len(unique) > 1:
        listing = "; ".join(f"{s['name']} ({s['ledger_account_number']}{', ' + str(s['city']) if s.get('city') else ''})" for s in unique)
        raise ValueError(f"Store name {store_name!r} is ambiguous; matching stores: {listing}. Be more specific or pass store_ledger_account_number.")
    raise ValueError(f"No Coop store matched {store_name!r}")


async def global_search(
    query: str = "",
    store: str | None = None,
    store_name: str | None = None,
    results_take: int = 4,
    stores_take: int = 4,
    recipes_take: int = 5,
    editorial_take: int = 4,
    pointshop_take: int = 6,
    include_food_boxes: bool = False,
    raw: bool = False,
) -> dict[str, Any]:
    """Global search across products, stores, recipes, editorial and pointshop."""
    if not query or not str(query).strip():
        raise ValueError("query must not be empty")
    for label, take in (("results_take", results_take), ("stores_take", stores_take), ("recipes_take", recipes_take), ("editorial_take", editorial_take), ("pointshop_take", pointshop_take)):
        if not isinstance(take, int) or isinstance(take, bool) or not 1 <= take <= 50:
            raise ValueError(f"{label} must be an integer between 1 and 50")
    resolved_store = await resolve_store_ledger(store_name=store_name, store_ledger_account_number=store) if (store_name or store) else "253000"
    client = get_client()
    result = await client.global_search(
        query=str(query).strip(),
        store=resolved_store,
        results_take=results_take,
        stores_take=stores_take,
        recipes_take=recipes_take,
        editorial_take=editorial_take,
        pointshop_take=pointshop_take,
        recipes_is_food_box=include_food_boxes,
    )

    if raw:
        return result

    return _normalize_global_search_response(result)


async def get_recipe(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    """Get recipe details by ID or URL."""
    detail_dict = await _fetch_detail(recipe_id, url)

    return _normalize_detail_response(detail_dict)


async def get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    """Get recipe ingredients by ID or URL."""
    detail_dict = await _fetch_detail(recipe_id, url)

    ingredients = parse_ingredients(_detail_ingredients(detail_dict))
    out: dict[str, Any] = {"ingredients": [ingredient_to_dict(ing) for ing in ingredients]}
    parts = detail_dict.get("recipePart") or detail_dict.get("parts") or []
    if isinstance(parts, list) and parts:
        groups = []
        for part in parts:
            part_dict = _plain(part) if not isinstance(part, dict) else part
            part_ings = part_dict.get("ingredients") or []
            if part_ings:
                groups.append({"name": str(part_dict.get("name") or ""), "ingredients": [ingredient_to_dict(i) for i in parse_ingredients(part_ings)]})
        if groups:
            out["ingredient_groups"] = groups
    return out


async def get_recipe_scaled_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
    servings: int | None = None,
) -> dict[str, Any]:
    """Get scaled recipe ingredients by ID or URL."""
    detail_dict = await _fetch_detail(recipe_id, url)

    # If servings not provided, return original ingredients
    if servings is None:
        # Check for pre-scaled ingredients first (for tests)
        ingredients_data = detail_dict.get("scaled_ingredients") or _detail_ingredients(detail_dict)
        ingredients = parse_ingredients(ingredients_data)
        return {"scaled_ingredients": [ingredient_to_dict(ing) for ing in ingredients]}

    original_servings = _original_servings(detail_dict)

    if servings <= 0:
        raise ValueError("Target servings must be a positive integer")

    ingredients = parse_ingredients(_detail_ingredients(detail_dict))
    scaled = scale_parsed_ingredients(ingredients, original_servings, servings)

    return {"scaled_ingredients": [ingredient_to_dict(ing) for ing in scaled]}


async def scale_recipe(
    recipe_id: int | str | None = None,
    url: str | None = None,
    servings: int | None = None,
) -> dict[str, Any]:
    """Scale a recipe to a different number of servings."""
    detail_dict = await _fetch_detail(recipe_id, url)

    original_servings = _original_servings(detail_dict)

    if not servings or servings <= 0:
        raise ValueError("Target servings must be a positive integer")

    ingredients = parse_ingredients(_detail_ingredients(detail_dict))
    scaled = scale_parsed_ingredients(ingredients, original_servings, servings)

    # Grouped scaling: preserve recipePart names (widget renders groups first).
    scaled_groups: list[dict[str, Any]] = []
    parts = detail_dict.get("recipePart") or detail_dict.get("parts") or []
    if isinstance(parts, list) and parts:
        for part in parts:
            part_dict = _plain(part) if not isinstance(part, dict) else part
            part_ings = part_dict.get("ingredients") or []
            if part_ings:
                scaled_groups.append(
                    {
                        "name": str(part_dict.get("name") or ""),
                        "ingredients": [ingredient_to_dict(i, scaled=i) for i in scale_parsed_ingredients(parse_ingredients(part_ings), original_servings, servings)],
                    }
                )
    if not scaled_groups:
        scaled_groups = [{"name": "", "ingredients": [ingredient_to_dict(ing, scaled=ing) for ing in scaled]}]

    return {
        "recipe_id": detail_dict.get("externalId") or detail_dict.get("external_id") or detail_dict.get("id") or detail_dict.get("recipe_id"),
        "name": detail_dict.get("name") or detail_dict.get("title"),
        "original_servings": original_servings,
        "target_servings": servings,
        "scaled_ingredients": [ingredient_to_dict(ing, scaled=ing) for ing in scaled],
        "scaled_ingredient_groups": scaled_groups,
    }


async def compare_recipes(
    recipe_ids: list[int | str] | None = None,
    urls: list[str] | None = None,
) -> dict[str, Any]:
    """Compare multiple recipes. Fetches individually (bulk comma param is rejected by Coop)."""
    if recipe_ids and urls:
        raise ValueError("Provide either recipe_ids or urls, not both (mixed identifiers are not supported)")
    ids: list[int | str] = []
    for rid in recipe_ids or []:
        ids.append(_validated_recipe_id(rid))
    for url in urls or []:
        ids.append(_recipe_id_from_url(url))
    # Dedupe preserving order (same recipe via duplicate id/url counts once).
    seen: set[str] = set()
    unique_ids: list[int | str] = []
    for rid in ids:
        if str(rid) not in seen:
            seen.add(str(rid))
            unique_ids.append(rid)
    ids = unique_ids
    if len(ids) < 2:
        raise ValueError("At least 2 recipes are required for comparison")
    if len(ids) > 5:
        raise ValueError("Maximum 5 recipes can be compared at once")

    recipes: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for rid in ids:
        try:
            detail_dict = await _fetch_detail(rid)
        except Exception as exc:
            logger.warning("compare_recipes: recipe %s failed: %s", _log_safe(rid), _log_safe(exc))
            errors.append({"recipe_id": rid, "error": _log_safe(exc)})
            continue
        norm = _normalize_detail_response(detail_dict)
        ext = detail_dict.get("externalId") or detail_dict.get("external_id")
        recipes.append(
            {
                "recipe_id": ext or norm["recipe_id"],
                "external_id": ext,
                "id": norm["id"],
                "name": norm["name"],
                "description": norm["description"],
                "image_url": norm["image_url"],
                "servings": norm["servings"],
                "cooking_time_minutes": norm["cooking_time_minutes"],
                "prep_time_minutes": norm["prep_time_minutes"],
                "difficulty": norm["difficulty"],
                "rating": norm["rating"],
                "calories_per_serving": norm["calories_per_serving"],
                "climate_impact_kg": norm.get("climate_impact_kg"),
                "nutrition": norm.get("nutrition") or {},
                "categories": norm.get("categories") or [],
                "url": norm.get("url"),
                "total_time": norm.get("total_time"),
                "ingredients": norm["ingredients"],
            }
        )
    if len(recipes) < 2:
        raise CoopAPIError(f"Could not retrieve at least 2 recipes for comparison (got {len(recipes)}): {errors}")

    for recipe in recipes:
        recipe["ingredients_count"] = len(recipe.get("ingredients") or [])

    # Common/different scalar fields (present values only; missing stays absent).
    # Equality is normalized (strings via _norm_term, floats rounded); a
    # missing value on ANY recipe excludes the field from `common`.
    # Rating 0 = unrated/missing (matches UI `rated()`), never a shared score.
    from .coop_api import _norm_term

    def _eq_key(v: Any) -> Any:
        if isinstance(v, str):
            return _norm_term(v)
        if isinstance(v, float):
            return round(v, 6)
        return v

    fields = ("servings", "cooking_time_minutes", "prep_time_minutes", "difficulty", "rating", "calories_per_serving", "climate_impact_kg")
    common: dict[str, Any] = {}
    differences: dict[str, dict[str, Any]] = {}
    for field in fields:
        values = {str(r.get("recipe_id") or r.get("id") or r.get("name")): r.get(field) for r in recipes}
        present = [v for v in values.values() if v is not None and not (field == "rating" and v == 0)]
        if not present:
            continue
        if len({_eq_key(v) for v in present}) == 1 and len(present) == len(values):
            common[field] = present[0]
        else:
            differences[field] = values

    def _names(recipe: dict[str, Any], key: str = "ingredients") -> set[str]:
        if key == "ingredients":
            return {_norm_term(str(i.get("name", ""))) for i in recipe.get("ingredients") or [] if i.get("name")}
        return {_norm_term(str(c)) for c in recipe.get("categories") or [] if c}

    shared = set.intersection(*[_names(r) for r in recipes]) if len(recipes) > 1 else set()
    if shared:
        common["shared_ingredients"] = sorted(shared)

    shared_cats = set.intersection(*[_names(r, "categories") for r in recipes]) if len(recipes) > 1 else set()
    if shared_cats and all(r.get("categories") for r in recipes):
        # Display originals from the first recipe carrying each shared value.
        display: dict[str, str] = {}
        for c in recipes[0].get("categories") or []:
            display.setdefault(_norm_term(str(c)), str(c))
        common["shared_categories"] = [display[k] for k in sorted(shared_cats) if k in display]

    return {
        "recipes": recipes,
        "count": len(recipes),
        "total": len(recipes),
        "errors": errors,
        "comparison": {"common": common, "differences": differences},
    }


async def get_recipe_categories() -> dict[str, Any]:
    """Get all recipe categories."""
    client = get_client()
    categories = await client.get_all_categories()
    return {"categories": categories}


async def get_cooking_time_bins() -> dict[str, Any]:
    """Get cooking time bins."""
    client = get_client()
    metadata = await client.get_filter_metadata()
    return {"cooking_time_bins": metadata.get("cooking_time_bins", [])}


async def get_filter_metadata() -> dict[str, Any]:
    """Get filter metadata (categories, meal types, difficulties, special diets)."""
    client = get_client()
    return await client.get_filter_metadata()


# ============================================================
# LOYALTY SERVICES
# ============================================================


async def get_loyalty_balance() -> dict[str, Any]:
    """Get loyalty balance."""
    client = get_client()
    balance = await client.get_loyalty_balance()
    return _normalize_loyalty_balance(balance)


async def get_loyalty_summary() -> dict[str, Any]:
    """Get yearly loyalty summary. Upstream endpoint has no year parameter."""
    client = get_client()
    summary = await client.get_loyalty_summary_yearly()
    return _normalize_loyalty_summary(summary)


async def get_loyalty_bonus_levels(limit: int = 50) -> dict[str, Any]:
    """Get bonus-progress levels (upstream ladder, not transactions)."""
    if limit is None or limit < 0:
        raise ValueError("limit must be a non-negative integer")
    client = get_client()
    timeline = await client.get_loyalty_bonus_levels()
    result = _normalize_loyalty_timeline(timeline)
    if "levels" in result:
        result["levels"] = result["levels"][:limit]
    return result


# ============================================================
# SHOPPING LIST SERVICES
# ============================================================


async def get_shopping_lists() -> dict[str, Any]:
    """Get all shopping lists."""
    client = get_client()
    lists = await client.get_shopping_lists()
    return {"shopping_lists": [_normalize_shopping_list(lst) for lst in lists]}


async def create_shopping_list(name: str) -> dict[str, Any]:
    """Create a new shopping list."""
    client = get_client()
    result = await client.create_shopping_list(name=name)
    return _normalize_shopping_list(result)


async def delete_shopping_list(shopping_list_id: str | int) -> dict[str, Any]:
    """Delete a shopping list."""
    client = get_client()
    await client.delete_shopping_list(shopping_list_id=shopping_list_id)
    return {"success": True, "shopping_list_id": shopping_list_id}


async def add_shopping_list_item(
    shopping_list_id: str | int,
    name: str,
    quantity: float | None = None,
    unit: str | None = None,
    placement: str | None = None,
) -> dict[str, Any]:
    """Add item to shopping list. Success = HTTP operation succeeded (upstream
    raises on non-2xx; {} on 204 means success with no body)."""
    client = get_client()
    result = await client.add_item_to_shopping_list(
        shopping_list_id=shopping_list_id,
        name=name,
        quantity=quantity,
        unit=unit,
        placement=placement,
    )
    if isinstance(result, dict) and result and result.get("name"):
        return {"success": True, "item": _normalize_shopping_list_item(result)}
    return {"success": True}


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
    """Update item in shopping list. Success = HTTP operation succeeded."""
    client = get_client()
    result = await client.update_item_in_shopping_list(
        shopping_list_id=shopping_list_id,
        product_id=product_id,
        name=name,
        quantity=quantity,
        unit=unit,
        placement=placement,
        is_checked=is_checked,
        external_ingredient_id=external_ingredient_id,
    )
    if isinstance(result, dict) and result and result.get("name"):
        return {"success": True, "item": _normalize_shopping_list_item(result)}
    return {"success": True}


async def toggle_shopping_list_item(
    shopping_list_id: str | int,
    product_id: str | int,
    is_checked: bool | None = None,
) -> dict[str, Any]:
    """Set checked state, or flip it when ``is_checked`` is omitted.

    Flip = fresh fetch at call time, then invert the latest value. Not atomic:
    Coop has no atomic toggle, so a concurrent Coop-app edit in between can be
    overwritten (fetch immediately before update minimises the window).
    Success is reported only after the update call itself succeeds
    ({} / HTTP 204 = success; upstream errors raise)."""
    if is_checked is None:
        lists = await get_shopping_lists()
        target = None
        for lst in lists.get("shopping_lists", []):
            if str(lst.get("id")) == str(shopping_list_id):
                for item in lst.get("items", []):
                    if str(item.get("id") or item.get("product_id")) == str(product_id):
                        target = item
                        break
            if target is not None:
                break
        if target is None:
            raise CoopAPIError(f"Shopping list item {product_id!r} not found in list {shopping_list_id!r}")
        is_checked = not bool(target.get("is_checked"))
    return await update_shopping_list_item(shopping_list_id=shopping_list_id, product_id=product_id, is_checked=is_checked)


async def delete_shopping_list_item(
    shopping_list_id: str | int,
    product_id: str | int | list[str | int],
) -> dict[str, Any]:
    """Delete item from shopping list."""
    client = get_client()
    await client.delete_item_from_shopping_list(
        shopping_list_id=shopping_list_id,
        product_id=product_id,
    )
    return {"success": True, "item_id": product_id}


async def execute_shopping_list_actions(
    actions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Execute multiple actions on a shopping list."""
    client = get_client()
    result = await client.execute_shopping_list_actions(actions)
    return result if isinstance(result, dict) else {"success": True, "result": result}


# ============================================================
# PERSONAL OFFERS SERVICES
# ============================================================


async def get_personal_offers(
    store_ledger: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Get personal offers. ``store_ledger`` (6-digit) filters upstream."""
    client = get_client()
    offers = await client.get_personal_offers(store_ledger=store_ledger)
    filtered = offers
    if limit and limit > 0:
        filtered = filtered[:limit]
    return {"offers": [_normalize_personal_offer(o) for o in filtered]}


async def activate_personal_offer(identifier: str) -> dict[str, Any]:
    """Activate a personal offer."""
    client = get_client()
    result = await client.activate_offer(identifier=identifier)
    return {"success": True, "offer": _normalize_personal_offer(result)}


async def add_offer_to_shopping_list(
    shopping_list_id: str | int,
    offer: Any,
) -> dict[str, Any]:
    """Add an offer (personal GKE or store campaign DKE) to a shopping list."""
    client = get_client()
    result = await client.add_offer_to_shopping_list(
        shopping_list_id=shopping_list_id,
        offer=offer,
    )
    return {"success": True, "result": result}


# ============================================================
# STORE SERVICES
# ============================================================


async def get_favorite_stores() -> dict[str, Any]:
    """Get favorite stores. The favorite-stores payload carries no
    address/coordinates, so enrich each store from get_store_info
    (best-effort per store; failures keep the favorite payload)."""
    client = get_client()
    stores = await client.get_favorite_stores()
    out: list[dict[str, Any]] = []
    for s in stores:
        normalized = _normalize_store(s)
        ledger = normalized.get("ledger_account_number")
        if ledger and (not normalized.get("address") and not normalized.get("latitude")):
            try:
                info = _normalize_store_info(await client.get_store_info(ledger_account_number=ledger))
                for key, value in info.items():
                    if value not in (None, "", 0, 0.0) and normalized.get(key) in (None, "", 0, 0.0):
                        normalized[key] = value
            except Exception:  # noqa: BLE001 - enrichment is best-effort
                pass
        out.append(normalized)
    return {"stores": out}


async def get_stores_by_coordinates(
    latitude: float,
    longitude: float,
    *,
    limit: int = 10,
) -> dict[str, Any]:
    """Get nearest stores by coordinates (default 10 nearest)."""
    client = get_client()
    stores = await client.get_stores_by_coordinates(
        latitude=latitude,
        longitude=longitude,
        limit=limit,
    )
    return {"stores": [_normalize_store(s) for s in stores]}


async def get_store_info(
    ledger_account_number: str | int | None = None,
    store_name: str | None = None,
    include_flyers: bool = False,
) -> dict[str, Any]:
    """Get store info by 6-digit ledger number or by store name (resolved)."""
    ledger = await resolve_store_ledger(store_name=store_name, store_ledger_account_number=ledger_account_number)
    client = get_client()
    try:
        store = await client.get_store_info(ledger_account_number=ledger, include_flyers=include_flyers)
    except TypeError:
        store = await client.get_store_info(ledger_account_number=ledger)
    return _normalize_store_info(store)


async def get_sorting_groups(
    store_ledger_account_number: str | int | None = None,
    store_name: str | None = None,
) -> dict[str, Any]:
    """Get sorting groups (with their campaign deals) for a store, by ledger or name."""
    ledger = await resolve_store_ledger(store_name=store_name, store_ledger_account_number=store_ledger_account_number)
    client = get_client()
    groups = await client.get_sorting_groups(store_ledger_account_number=ledger)
    return {"store_ledger_account_number": ledger, "sorting_groups": [_normalize_sorting_group(g, with_deals=True) for g in groups]}


async def get_store_offers(
    store_name: str | None = None,
    store_ledger_account_number: str | int | None = None,
) -> dict[str, Any]:
    """Get non-personal store offers/campaigns for one store (by name or ledger).

    Uses the same upstream sorting-groups payload as ``get_sorting_groups``
    but structures the campaigns/products inside each group. Personal member
    offers live in ``get_personal_offers`` and are never mixed in here.
    """
    ledger = await resolve_store_ledger(store_name=store_name, store_ledger_account_number=store_ledger_account_number)
    resolved_name: str | None = None
    if store_name:
        resolved_name = " ".join(str(store_name).split())
    else:
        try:
            resolved_name = (_normalize_store_info(await get_client().get_store_info(ledger_account_number=ledger))).get("name")
        except CoopAPIError:
            resolved_name = None
    client = get_client()
    get_offers = getattr(client, "get_store_offers", None)
    if callable(get_offers):
        try:
            groups = await get_offers(ledger)
        except TypeError:
            groups = await client.get_sorting_groups(store_ledger_account_number=ledger)
    else:
        groups = await client.get_sorting_groups(store_ledger_account_number=ledger)
    normalized = [_normalize_sorting_group(g, with_deals=True) for g in groups]
    # The "Alla" group duplicates every campaign from the category
    # groups; offers_count counts each campaign once.
    unique_deals: set[str] = set()
    for g in normalized:
        for deal in g.get("deals") or []:
            key = str(deal.get("campaign_id") or deal.get("id") or deal.get("name") or "")
            if key:
                unique_deals.add(key)
    return {
        "store_ledger_account_number": ledger,
        "store_name": resolved_name,
        "sorting_groups": normalized,
        "offers_count": len(unique_deals),
    }


# ============================================================
# PURCHASE HISTORY SERVICES
# ============================================================


async def get_purchase_history(
    year: int,
    month: int,
) -> dict[str, Any]:
    """Get purchase history (live shape: timestamp/description/monetaryValue
    transactions; no per-purchase items or store ledger upstream — the
    ledger is resolved from the store name when possible)."""
    client = get_client()
    history = await client.get_purchase_history(year=year, month=month)
    normalized = _normalize_purchase_history(history)
    # Enrich store_ledger from distinct store names (best-effort; the
    # purchasehistory payload itself carries only the store name).
    ledgers: dict[str, str | None] = {}
    for p in normalized.get("purchases", []):
        name = p.get("store_name")
        if name and not p.get("store_ledger"):
            if name not in ledgers:
                try:
                    ledgers[name] = await resolve_store_ledger(store_name=name)
                except Exception:  # noqa: BLE001 - enrichment is best-effort
                    ledgers[name] = None
            if ledgers[name]:
                p["store_ledger"] = ledgers[name]
    return normalized


# ============================================================
# EXTENDED LOYALTY / ACCOUNT SERVICES (raw upstream shapes)
# ============================================================


async def get_household() -> dict[str, Any]:
    return _plain(await get_client().get_household())


async def get_associations() -> dict[str, Any]:
    return _plain(await get_client().get_associations())


async def get_eligible_for_points() -> dict[str, Any]:
    return {"eligible_for_points": bool(await get_client().get_eligible_for_points())}


async def get_points_matrix(levels: int = 5) -> dict[str, Any]:
    return _plain(await get_client().get_points_matrix(levels=levels))


async def get_expiring_points(year: int) -> dict[str, Any]:
    return {"expiring_points": [_plain(x) for x in await get_client().get_expiring_points(year)]}


async def get_monthly_earnings(year: int, month: int) -> dict[str, Any]:
    return _plain(await get_client().get_monthly_earnings(year, month))


async def get_previous_summary() -> dict[str, Any]:
    return _plain(await get_client().get_previous_summary())


async def get_timeline_summary() -> dict[str, Any]:
    return _plain(await get_client().get_timeline_summary())


async def get_consumption() -> dict[str, Any]:
    return _plain(await get_client().get_consumption())


async def get_consumption_peer() -> dict[str, Any]:
    return _plain(await get_client().get_consumption_peer())


async def get_health_summary() -> dict[str, Any]:
    return _plain(await get_client().get_health_summary())


async def get_voucher_details(code: str) -> dict[str, Any]:
    return _plain(await get_client().get_voucher_details(code))


async def get_point_transactions(*, from_date: str | None = None, to_date: str | None = None, year: int | None = None, month: int | None = None, page: int = 0, size: int = 5) -> dict[str, Any]:
    rows = await get_client().get_point_transactions(from_date=from_date, to_date=to_date, year=year, month=month, page=page, size=size)
    return {"transactions": [_plain(x) for x in rows]}


async def get_point_withdrawals(*, from_date: str | None = None, to_date: str | None = None, year: int | None = None, month: int | None = None, page: int = 0, size: int = 5) -> dict[str, Any]:
    rows = await get_client().get_point_withdrawals(from_date=from_date, to_date=to_date, year=year, month=month, page=page, size=size)
    return {"transactions": [_plain(x) for x in rows]}


async def get_bonus_transactions(*, from_date: str | None = None, to_date: str | None = None, year: int | None = None, month: int | None = None, page: int = 0, size: int = 5) -> dict[str, Any]:
    return _plain(await get_client().get_bonus_transactions(from_date=from_date, to_date=to_date, year=year, month=month, page=page, size=size))


async def purchase_offer(offer_id: str | int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    result = await get_client().purchase_offer(offer_id, payload)
    return _plain(result) if not isinstance(result, dict) else result


async def add_household_member(social_security_number: str) -> dict[str, Any]:
    result = await get_client().add_household_member(social_security_number)
    return _plain(result) if not isinstance(result, dict) else result


async def get_connected_cards() -> dict[str, Any]:
    return {"connected_cards": [_plain(x) for x in await get_client().get_connected_cards()]}


async def add_connected_card(payload: dict[str, Any]) -> dict[str, Any]:
    result = await get_client().add_connected_card(payload)
    return _plain(result) if not isinstance(result, dict) else result


async def delete_connected_card(card_id: str | int) -> dict[str, Any]:
    result = await get_client().delete_connected_card(card_id)
    return _plain(result) if not isinstance(result, dict) else result


# ============================================================
# EXTENDED STORE SERVICES
# ============================================================


async def get_stores_by_ids(store_ids: list[str | int]) -> dict[str, Any]:
    stores = await get_client().get_stores_by_ids(store_ids)
    return {"stores": [_plain(x) for x in stores]}


async def add_favorite_store(ledger_id: str | int) -> dict[str, Any]:
    result = await get_client().add_favorite_store(ledger_id)
    return {"success": True, "result": _plain(result) if not isinstance(result, dict) else result}


async def remove_favorite_store(ledger_id: str | int) -> dict[str, Any]:
    result = await get_client().remove_favorite_store(ledger_id)
    return {"success": True, "result": _plain(result) if not isinstance(result, dict) else result}


async def get_store_sub_pages(ledger_id: str | int) -> dict[str, Any]:
    return {"sub_pages": [_plain(x) for x in await get_client().get_store_sub_pages(ledger_id)]}


async def get_store_campaign_page(name: str) -> dict[str, Any]:
    return _plain(await get_client().get_store_campaign_page(name))


# ============================================================
# PROFILE SERVICES
# ============================================================


async def get_profile() -> dict[str, Any]:
    result = await get_client().get_profile()
    return _plain(result) if result is not None else {}


async def create_default_profile() -> dict[str, Any]:
    return _plain(await get_client().create_default_profile())


async def update_profile(payload: dict[str, Any]) -> dict[str, Any]:
    return _plain(await get_client().update_profile(payload))


async def get_favorite_products() -> dict[str, Any]:
    return {"favorite_products": [_plain(x) for x in await get_client().get_favorite_products()]}


async def add_favorite_product(product_id: str | int) -> dict[str, Any]:
    result = await get_client().add_favorite_product(product_id)
    return {"success": True, "result": _plain(result) if not isinstance(result, dict) else result}


async def remove_favorite_product(product_id: str | int) -> dict[str, Any]:
    result = await get_client().remove_favorite_product(product_id)
    return {"success": True, "result": _plain(result) if not isinstance(result, dict) else result}


async def get_current_user() -> dict[str, Any]:
    return _plain(await get_client().get_current_user())


async def get_customer_data() -> dict[str, Any]:
    """Own customer record with a derived membership summary (consumer
    association + member-since from the MEMBERSHIP engagement).
    socialSecurityNumber is redacted at the coop-api model level and
    stripped again here so it can never reach tool results/logs."""
    data = _plain(await get_client().get_customer_data())
    info = data.get("information") if isinstance(data, dict) else None
    if isinstance(info, dict):
        info.pop("socialSecurityNumber", None)
    engagements = data.get("engagements") if isinstance(data, dict) else None
    for eng in engagements or []:
        if isinstance(eng, dict) and eng.get("name") == "MEMBERSHIP":
            data["membership"] = {
                "association_name": eng.get("associationName"),
                "association_code": eng.get("associationCode"),
                "association_number": eng.get("associationNumberOm"),
                "member_since": eng.get("validFrom"),
                "status": eng.get("status"),
            }
            break
    return data


# ============================================================
# SMART SHOPPING LIST SERVICES
# ============================================================


async def get_smart_shopping_lists() -> dict[str, Any]:
    return _plain(await get_client().get_smart_shopping_lists())


async def get_smart_shopping_list(list_id: str | int) -> dict[str, Any]:
    result = await get_client().get_smart_shopping_list(list_id)
    return _plain(result) if not isinstance(result, dict) else result


async def get_suggested_list() -> dict[str, Any]:
    return _plain(await get_client().get_suggested_list(), keep_raw=False)


async def save_suggested_list(name: str, products: list[dict[str, Any]]) -> dict[str, Any]:
    result = await get_client().save_suggested_list(name, products)
    plain = _plain(result) if not isinstance(result, dict) else result
    # Never report success for an empty list when products were sent:
    # upstream silently drops unusable rows (e.g. id=null passthroughs).
    sent = [p for p in products or [] if isinstance(p, dict) and p.get("name")]
    saved_products = plain.get("products") if isinstance(plain, dict) else None
    if sent and isinstance(saved_products, list) and not saved_products:
        raise CoopAPIError("save_suggested_list: upstream saved an empty list (products were rejected/dropped)")
    return {"success": True, "result": plain}


async def search_ingredients(name: str) -> dict[str, Any]:
    return {"ingredients": [_plain(x) for x in await get_client().search_ingredients(name)]}


async def get_grouped_recommendations(amount: int = 150) -> dict[str, Any]:
    return _plain(await get_client().get_grouped_recommendations(amount=amount), keep_raw=False)


async def rename_smart_shopping_list(list_id: str | int, name: str) -> dict[str, Any]:
    result = await get_client().rename_smart_shopping_list(list_id, name)
    return {"success": True, "result": _plain(result) if not isinstance(result, dict) else result}


async def add_recipe_to_smart_list(list_id: str | int, recipe_id: str | int, ingredients: Any = None) -> dict[str, Any]:
    # Upstream expects ProductRequest[]: JSON null -> 415, {} -> 400
    # ("could not be converted to ProductRequest[]"); [] works live.
    if ingredients is None:
        ingredients = []
    result = await get_client().add_recipe_to_smart_list(list_id, recipe_id, ingredients)
    return {"success": True, "result": _plain(result) if not isinstance(result, dict) else result}


def _recipe_ids_in_list(lst: Any) -> set[str]:
    """Collect recipe ids referenced by a shopping list (dict or object).

    The real Coop API returns each shopping list as a plain dict with "id"/
    "name"/"items", where items carry recipe_id/recipeId (or a top-level
    RecipeIds/Products raw block). Older code read object attributes
    (lst.id/.raw/.items) which worked only with object-like fakes and threw
    generic AttributeError/TypeError on real dicts — masking a successful
    add as a generic error. This helper handles both shapes via _get.
    """
    ids: set[str] = set()
    for key in ("RecipeIds", "recipeIds", "recipe_ids"):
        val = _get(lst, key)
        if val:
            ids.update(str(x) for x in val if x is not None)
    items = _get(lst, "items")
    if isinstance(items, list):
        for item in items:
            rid = _get(item, "recipe_id", "recipeId", "recipeID")
            if rid is not None:
                ids.add(str(rid))
    return ids


def _scaled_product_rows(
    ingredients: list[ParsedIngredient], original_servings: int, target_servings: int
) -> list[dict[str, Any]]:
    """Build Coop ProductRequest rows from ingredients scaled to target_servings.

    Scalable items get their quantity multiplied; non-scalable items (salt,
    pepper, oil, water, pans, etc.) keep their original quantities — correct
    scaling semantics. Duplicates are NOT merged (each ingredient becomes its
    own row, matching the API's behavior when given explicit rows).

    Row shape: {"name": str, "quantity": str, "unit": str | omitted} — the
    same ProductRequest schema the API accepts for an ingredients override.
    Non-numeric/non-scalable items with no parsed quantity still get a name-only
    row so they are not dropped.
    """
    scaled = scale_parsed_ingredients(ingredients, original_servings, target_servings)
    rows: list[dict[str, Any]] = []
    for ing in scaled:
        row: dict[str, Any] = {"name": ing.name}
        if ing.quantity_min is not None:
            if ing.quantity_max is not None and ing.quantity_max != ing.quantity_min:
                row["quantity"] = (
                    f"{format_quantity(ing.quantity_min)}–{format_quantity(ing.quantity_max)}"
                )
            else:
                row["quantity"] = format_quantity(ing.quantity_min)
        if ing.unit:
            row["unit"] = ing.unit
        rows.append(row)
    return rows


async def add_recipe_to_shopping_list(
    shopping_list_id: str | int,
    recipe_id: str | int,
    ingredients: Any = None,
    servings: int | None = None,
) -> dict[str, Any]:
    """Add a recipe to a regular shopping list and verify by read-back."""
    if ingredients is not None:
        if isinstance(ingredients, dict):
            ingredients = [ingredients]
        elif not isinstance(ingredients, list) or not ingredients:
            raise CoopAPIError("ingredients must be a non-empty list or a single product row; omit ingredients to add the full recipe")

    # Optional scaling: when servings is given and no explicit ingredients are
    # passed, fetch the recipe and scale its ingredients before adding, so the
    # list receives scaled quantities instead of the API's original-portion
    # expansion. Explicit `ingredients` takes precedence over `servings`.
    scaled_applied = False
    if servings is not None and ingredients is None:
        if servings <= 0:
            raise CoopAPIError("servings must be a positive integer")
        detail_dict = await _fetch_detail(recipe_id)
        try:
            original_servings = _original_servings(detail_dict)
        except ValueError as exc:
            raise CoopAPIError(f"Cannot scale recipe {recipe_id} to {servings} servings: {_log_safe(exc)}") from exc
        parsed = parse_ingredients(_detail_ingredients(detail_dict))
        ingredients = _scaled_product_rows(parsed, original_servings, servings)
        scaled_applied = True

    # Snapshot the list so a successful POST can be distinguished from a no-op.
    before_count: int | None = None
    try:
        lists = await get_client().get_shopping_lists()
        target = next((lst for lst in lists if str(_get(lst, "id")) == str(shopping_list_id)), None)
        if target is not None:
            items = _get(target, "items")
            before_count = len(items) if isinstance(items, list) else None
    except Exception:  # noqa: BLE001 - snapshot is best-effort
        before_count = None

    result = await get_client().add_recipe_to_shopping_list(shopping_list_id, recipe_id, ingredients)
    data = result if isinstance(result, dict) else {}
    expected = {str(recipe_id)}
    internal = data.get("internal_recipe_id")
    if internal:
        expected.add(str(internal))

    last_error: Exception | None = None
    for _ in range(3):
        try:
            lists = await get_client().get_shopping_lists()
        except Exception as err:  # noqa: BLE001 - read-back is best-effort verification
            last_error = err
            await asyncio.sleep(0.5)
            continue
        target = next((lst for lst in lists if str(_get(lst, "id")) == str(shopping_list_id)), None)
        if target is None:
            last_error = CoopAPIError(f"Shopping list {shopping_list_id} not found after add")
            await asyncio.sleep(0.5)
            continue
        if expected & _recipe_ids_in_list(target):
            return {"success": True, **data, "verified": True, "scaled": scaled_applied, "servings": servings}
        items = _get(target, "items")
        after_count = len(items) if isinstance(items, list) else None
        if before_count is not None and after_count is not None and after_count > before_count:
            # Items were added but the read-back hasn't attributed them to a
            # recipe id yet (eventual consistency / different linkage shape).
            return {"success": True, **data, "verified": True, "scaled": scaled_applied, "servings": servings}
        last_error = CoopAPIError(f"Recipe {recipe_id} not found in list {shopping_list_id} after add")
        await asyncio.sleep(0.5)

    raise CoopAPIError(f"Recipe {recipe_id} was not verified in shopping list {shopping_list_id} after add: {last_error}")


async def remove_recipe_from_smart_list(list_id: str | int, recipe_id: str | int) -> dict[str, Any]:
    result = await get_client().remove_recipe_from_smart_list(list_id, recipe_id)
    plain = _plain(result) if not isinstance(result, dict) else result
    # Upstream answers success even when the recipe was never in the
    # list; verify by read-back when possible instead of claiming a
    # removal that did not happen.
    try:
        current = await get_smart_shopping_list(list_id)
    except Exception:  # noqa: BLE001 - read-back is best-effort verification
        current = {}
    lst = current.get("shoppingList") if isinstance(current.get("shoppingList"), dict) else current
    recipe_ids = [str(r) for r in (lst.get("recipeIds") or lst.get("recipe_ids") or []) if r is not None]
    if recipe_ids and str(recipe_id) in recipe_ids:
        raise CoopAPIError(f"Recipe {recipe_id} is still in smart list {list_id} after removal")
    return {"success": True, "result": plain}


# ============================================================
# PERSONALIZATION SEARCH SERVICES
# ============================================================


async def search_products(query: str, *, store_id: str | int | None = None, page: int = 0, take: int = 20, quick_search: bool = False) -> dict[str, Any]:
    return _plain(await get_client().search_products(query, store_id=store_id, page=page, take=take, quick_search=quick_search), keep_raw=False)


async def search_stores_query(query: str, *, take: int = 4) -> dict[str, Any]:
    return _plain(await get_client().search_stores_query(query, take=take), keep_raw=False)


async def search_entities(query: str, *, store_id: str | int | None = "253000", take: int = 20, page: int = 0) -> dict[str, Any]:
    return _plain(await get_client().search_entities(query, store_id=store_id, take=take, page=page), keep_raw=False)


async def search_entities_by_attribute(body: dict[str, Any], *, store_id: str | int | None = None) -> dict[str, Any]:
    return _plain(await get_client().search_entities_by_attribute(body, store_id=store_id), keep_raw=False)


async def search_entities_by_id(ids: list[str | int], *, store_id: str | int | None = None) -> dict[str, Any]:
    return {"entities": [_plain(x, keep_raw=False) for x in await get_client().search_entities_by_id(ids, store_id=store_id)]}


async def search_pointshop_by_id(ids: list[str | int], *, store_id: str | int | None = None) -> dict[str, Any]:
    try:
        rows = await get_client().search_pointshop_by_id(ids, store_id=store_id)
    except TypeError:
        rows = await get_client().search_pointshop_by_id(ids)
    return {"entities": [_plain(x, keep_raw=False) for x in rows]}


async def search_pointshop(query: str = "", *, take: int = 20, page: int = 0) -> dict[str, Any]:
    return _plain(await get_client().search_pointshop(query, take=take, page=page), keep_raw=False)


async def autocomplete(query: str, *, take: int = 5) -> dict[str, Any]:
    return _plain(await get_client().autocomplete(query, take=take), keep_raw=False)


async def get_related_products(product_id: str | int, *, take: int = 10, store_id: str | int | None = None) -> dict[str, Any]:
    return _plain(await get_client().get_related_products(product_id, take=take, store_id=store_id), keep_raw=False)


async def get_related_products_multiple(product_ids: list[str | int], *, take: int = 10, store_id: str | int | None = None) -> dict[str, Any]:
    return _plain(await get_client().get_related_products_multiple(product_ids, take=take, store_id=store_id), keep_raw=False)


async def get_product_promotions(body: dict[str, Any], *, store_id: str | int | None = None) -> dict[str, Any]:
    return _plain(await get_client().get_product_promotions(body, store_id=store_id), keep_raw=False)


async def get_popular_recommendations(*, store_id: str | int | None = None, take: int = 20) -> dict[str, Any]:
    return _plain(await get_client().get_popular_recommendations(store_id=store_id, take=take), keep_raw=False)


async def get_basket_recommendations(body: dict[str, Any], *, store_id: str | int | None = None) -> dict[str, Any]:
    return _plain(await get_client().get_basket_recommendations(body, store_id=store_id), keep_raw=False)


async def get_complementary_recommendations(body: dict[str, Any], *, store_id: str | int | None = None) -> dict[str, Any]:
    return _plain(await get_client().get_complementary_recommendations(body, store_id=store_id), keep_raw=False)


async def get_recent_recommendations(*, behavior_type: str | None = None, page: int = 0, take: int = 20, store_id: str | int | None = None) -> dict[str, Any]:
    return _plain(await get_client().get_recent_recommendations(behavior_type=behavior_type, page=page, take=take, store_id=store_id), keep_raw=False)


async def get_recent_recipe_recommendations(*, take: int = 20, page: int = 0, behavior_type: str | None = None) -> dict[str, Any]:
    return _plain(await get_client().get_recent_recipe_recommendations(take=take, page=page, behavior_type=behavior_type), keep_raw=False)


async def get_article_sustainability(article_id: str | int) -> dict[str, Any]:
    return _plain(await get_client().get_article_sustainability(article_id), keep_raw=False)


# ============================================================
# RECIPE EXTRA SERVICES
# ============================================================


async def get_recipe_rating(recipe_id: str | int) -> dict[str, Any]:
    return _plain(await get_client().get_recipe_rating(recipe_id))


async def get_my_recipe_rating(recipe_id: str | int) -> dict[str, Any]:
    return _plain(await get_client().get_my_recipe_rating(recipe_id))


async def rate_recipe(recipe_id: str | int, rating: int) -> dict[str, Any]:
    result = await get_client().rate_recipe(recipe_id, rating)
    return _plain(result) if not isinstance(result, dict) else result


async def get_recipe_comments(recipe_id: str | int) -> dict[str, Any]:
    return {"comments": [_plain(x) for x in await get_client().get_recipe_comments(recipe_id)]}


async def save_recipe_comment(recipe_id: str | int, author_name: str, comment: str) -> dict[str, Any]:
    result = await get_client().save_recipe_comment(recipe_id, author_name, comment)
    return {"success": True, "result": _plain(result) if not isinstance(result, dict) else result}


async def get_favorite_recipes() -> dict[str, Any]:
    return {"recipes": [_plain(x) for x in await get_client().get_favorite_recipes()]}


async def save_favorite_recipe(recipe_id: str | int) -> dict[str, Any]:
    return {"success": True, "favorite": bool(await get_client().save_favorite_recipe(recipe_id))}

async def update_recipe_comment(comment_id: str | int, content: str) -> dict[str, Any]:
    """Update an existing recipe comment."""
    client = get_client()
    result = await client.update_recipe_comment(comment_id=comment_id, content=content)
    return _plain(result) if not isinstance(result, dict) else result


async def delete_recipe_comment(comment_id: str | int) -> dict[str, Any]:
    """Delete a recipe comment."""
    client = get_client()
    result = await client.delete_recipe_comment(comment_id=comment_id)
    return _plain(result) if not isinstance(result, dict) else result



async def remove_favorite_recipe(recipe_id: str | int) -> dict[str, Any]:
    # Upstream's boolean is the operation result, not the new favorite
    # state — after a successful removal the recipe is NOT a favorite.
    await get_client().remove_favorite_recipe(recipe_id)
    return {"success": True, "favorite": False}


async def get_recipe_category_list() -> dict[str, Any]:
    result = await get_client().get_recipe_category_list()
    if isinstance(result, list):
        return {"categories": result}
    return _plain(result) if not isinstance(result, dict) else result


async def get_recipe_categories_by_id(recipe_id: str | int) -> dict[str, Any]:
    result = await get_client().get_recipe_categories_by_id(recipe_id)
    if isinstance(result, list):
        return {"categories": result}
    return _plain(result) if not isinstance(result, dict) else result


async def search_recipes_by_ean(eans: Any) -> dict[str, Any]:
    """Search recipes by EAN barcode(s). Upstream expects {"eans": [...]} not [....]."""
    client = get_client()
    # Wrap in {"eans": ...} if it's a list/tuple; pass through otherwise
    payload = {"eans": eans} if isinstance(eans, (list, tuple)) else eans
    result = await client.search_recipes_by_ean(payload)
    return _plain(result) if not isinstance(result, dict) else result


# ============================================================
# NORMALIZATION HELPERS
# ============================================================


def _https_image_url(value: Any) -> str | None:
    """Upstream imageUrls are http:// (e.g. res.cloudinary.com) — blocked as
    mixed content in the HTTPS MCP-App iframe; the hosts serve HTTPS fine."""
    if not isinstance(value, str) or not value.strip():
        return None
    url = value.strip()
    return f"https://{url[7:]}" if url.startswith("http://") else url


def _first(item: dict[str, Any], *keys: str) -> Any:
    """First non-None value among keys (0/'' preserved — unlike `or` chains)."""
    for key in keys:
        if item.get(key) is not None:
            return item[key]
    return None


def _snake_key(key: str) -> str:
    """camelCase/PascalCase -> snake_case; already-snake keys pass through.

    Keys that are not plain identifiers after slugifying (spaces etc.) are
    returned slugified deterministically so passthrough never drops a field
    silently."""
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key)
    s = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", "_", s)
    s = re.sub(r"[^a-zA-Z0-9_]+", "_", s).strip("_").lower()
    return s or key


def _passthrough(raw: dict[str, Any]) -> dict[str, Any]:
    """Every raw field, snake_cased. Curated fields overlay this (curated wins).

    Values pass through as served (None/0 included); non-JSON-serializable
    values are skipped. Duplicate snake keys: first occurrence wins so the
    upstream model's already-snake duplicate (e.g. ``carb_gram`` alongside
    ``carbGram``) doesn't clobber anything."""
    import json

    out: dict[str, Any] = {}
    for k, v in raw.items():
        if not isinstance(k, str):
            continue
        sk = _snake_key(k)
        if sk in out:
            continue
        try:
            json.dumps(v)
        except (TypeError, ValueError):
            continue
        out[sk] = v
    return out


# Facet group labels (upstream vocabulary, incl. lowercase variants seen
# live on detail categories). These label a group; they are not categories
# themselves and must never surface as recipe badges/tags.
_CATEGORY_GROUP_LABELS = frozenset(
    {
        "typ av rätt",
        "måltid",
        "svårighetsgrad",
        "specialkost",
        "ingrediens",
        "vegetariskt/veganskt",
        "tillfälle",
        "världens mat",
        "familjefavoriter",
    }
)


def _climate_kg(value: Any) -> float | None:
    """Climate impact per serving; numeric > 0 only (0/missing = not served)."""
    return float(value) if isinstance(value, (int, float)) and value > 0 else None


def _dedupe_categories(values: list[str], drop_labels: bool = False) -> list[str]:
    """Dedupe categories case-insensitively, first-seen casing/order wins.

    drop_labels additionally removes facet group labels (detail nested form)."""
    seen: set[str] = set()
    out: list[str] = []
    for v in values:
        key = " ".join(v.split()).casefold()
        if not key or (drop_labels and key in _CATEGORY_GROUP_LABELS) or key in seen:
            continue
        seen.add(key)
        out.append(v)
    return out


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for entry in value:
        if isinstance(entry, str) and entry:
            out.append(entry)
        elif isinstance(entry, dict):
            for key in ("value", "name", "item"):
                if isinstance(entry.get(key), str) and entry[key]:
                    out.append(entry[key])
                    break
    return out


def _parse_minutes_value(value: Any) -> int | None:
    from .coop_api import _parse_minutes

    return _parse_minutes(value)


def _normalize_search_response(data: dict[str, Any]) -> dict[str, Any]:
    """Normalize search response; total = upstream matches, returned = len(recipes).

    URLs always pass through safe_coop_url (SSRF hardening retained).
    """
    results = data.get("results", {}) if isinstance(data, dict) else {}
    items = results.get("items", []) or []
    total = results.get("count")
    if not isinstance(total, int):
        total = results.get("upstream_total") if isinstance(results.get("upstream_total"), int) else len(items)
    # Canonical upstream_total may be None (upstream omitted results.count);
    # legacy `total` above stays an int for old consumers and is never canonical.
    upstream_total = results.get("upstream_total")
    if not isinstance(upstream_total, int):
        upstream_total = results.get("count") if isinstance(results.get("count"), int) else None
    returned_count = results.get("returned_count")
    if not isinstance(returned_count, int):
        returned_count = len(items)
    filtered_count = results.get("filtered_count")
    if not isinstance(filtered_count, int):
        filtered_count = len(items)
    count_is_partial = results.get("count_is_partial")
    if not isinstance(count_is_partial, bool):
        count_is_partial = upstream_total is None or bool(filtered_count != returned_count and upstream_total > returned_count)
    facets = results.get("facets", []) or []

    recipes = []
    seen_ids: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        recipe_id = _first(item, "id", "recipe_id", "externalId")
        key = str(recipe_id) if recipe_id is not None else None
        if key is not None:
            if key in seen_ids:
                continue
            seen_ids.add(key)
        image = _https_image_url(_first(item, "imageUrl", "image_url", "image"))
        raw_time = _first(item, "cookingTime", "cooking_time", "totalTime", "total_time")
        # Full passthrough first (everything upstream serves per item, e.g.
        # climate_impact_kg, salt_gram, *_percent); curated fields overlay.
        recipe = _passthrough(item)
        recipe.pop("cooking_instructions", None)  # raw HTML; detail endpoint owns split steps
        recipe.update(
            {
                "id": recipe_id,
                "recipe_id": recipe_id,
                "name": _first(item, "name", "title") or "",
                "description": _first(item, "description", "shortDescription", "preamble"),
                "url": safe_coop_url(item.get("url"), recipe_id),
                "image_url": image,
                "image": image,
                "rating": _first(item, "averageRating", "average_rating", "rating"),
                "number_of_votes": _first(item, "numberOfVotes", "number_of_votes"),
                "cooking_time": raw_time,
                "cooking_time_minutes": _parse_minutes_value(raw_time),
                "difficulty": _first(item, "difficulty"),
                "servings": _first(item, "yieldValue", "yield_value", "servings", "numberOfServings"),
                "categories": _dedupe_categories(_str_list(item.get("categories"))),
                "ingredients": _str_list(item.get("ingredients")),
                "climate_impact_kg": _climate_kg(_first(item, "climateImpactKg", "climate_impact_kg")),
            }
        )
        recipes.append(recipe)

    categories_flat: list[str] = []
    seen_cats: set[str] = set()
    for r in recipes:
        for c in r.get("categories") or []:
            if c not in seen_cats:
                seen_cats.add(c)
                categories_flat.append(c)

    return {
        "recipes": recipes,
        "items": recipes,
        # Canonical count split (see coop_api.search_recipes).
        "upstream_total": upstream_total,
        "returned_count": returned_count,
        "filtered_count": filtered_count,
        "count_is_partial": count_is_partial,
        "pages_fetched": results.get("pages_fetched") if isinstance(results.get("pages_fetched"), int) else None,
        "duplicates_removed": results.get("duplicates_removed") if isinstance(results.get("duplicates_removed"), int) else 0,
        "filter_counts": results.get("filter_counts") if isinstance(results.get("filter_counts"), dict) else {},
        "pagination_complete": results.get("pagination_complete") if isinstance(results.get("pagination_complete"), bool) else not count_is_partial,
        "pagination_error": results.get("pagination_error"),
        "active_sort": results.get("active_sort"),
        "active_filters": results.get("active_filters") or {},
        "exclusion_matches": results.get("exclusion_matches") or [],
        "excluded_count": results.get("excluded_count") if isinstance(results.get("excluded_count"), int) else 0,
        "exclusion_truncated": bool(results.get("exclusion_truncated")),
        "excluded_terms_still_present": results.get("excluded_terms_still_present") or [],
        "recipes_without_ingredient_data": results.get("recipes_without_ingredient_data") if isinstance(results.get("recipes_without_ingredient_data"), int) else 0,
        # Legacy aliases: total == upstream_total (never match count);
        # returned == len(final recipes) (post-filter, post-limit).
        "total": total,
        "returned": len(recipes),
        "categories": categories_flat,
        "facets": facets,
    }


def _normalize_detail_response(detail: Any) -> dict[str, Any]:
    """Normalize recipe detail (dict or upstream dataclass, incl. raw merge)."""
    d = _plain(detail) if not isinstance(detail, dict) else detail
    ingredients = _detail_ingredients(d) if isinstance(d, dict) else []
    servings = _get(d, "servings", "numberOfServings", "yieldValue", "yield_value")
    image = _https_image_url(_get(d, "imageUrl", "image_url", "image"))

    # Ingredient groups from recipePart[] (part name preserved).
    ingredient_groups: list[dict[str, Any]] = []
    parts = d.get("recipePart") or d.get("parts") or []
    if isinstance(parts, list):
        for part in parts:
            part_dict = _plain(part) if not isinstance(part, dict) else part
            part_ingredients = part_dict.get("ingredients") or []
            if part_ingredients:
                ingredient_groups.append({"name": str(part_dict.get("name") or ""), "ingredients": [ingredient_to_dict(i) for i in parse_ingredients(part_ingredients)]})

    # Instructions: list as-is, or HTML/text split into steps. Each element
    # is flattened through the same splitter so <p>/<br>/newlines/embedded
    # "1. 2. 3." numbering inside one string still become separate steps.
    # Raw cookingInstructions first: the upstream model's `instructions` is
    # tag-stripped WITHOUT separators (one joined string), which defeats the
    # splitter below and collapses every recipe to a single step.
    raw_instructions = _get(d, "cookingInstructions", "cooking_instructions", "instructions", "recipeInstructions")
    instructions: list[str] = []
    entities = {"apos": "'", "quot": '"', "#39": "'", "amp": "&", "lt": "<", "gt": ">", "nbsp": " "}
    if isinstance(raw_instructions, list):
        items = [str(s.get("text") or s.get("description") or s) if isinstance(s, dict) else str(s) for s in raw_instructions]
    elif isinstance(raw_instructions, str) and raw_instructions.strip():
        items = [raw_instructions]
    else:
        items = []
    for item in items:
        text = item
        for ent, repl in entities.items():
            text = text.replace(f"&{ent};", repl)
        text = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li|h[1-6])\s*>|<li\b[^>]*>", "\n", text)
        text = re.sub(r"<[^>]+>", " ", text)
        for chunk in re.split(r"\n+", text):
            chunk = chunk.strip()
            if not chunk:
                continue
            chunk = re.sub(r"^(\d+)[.)]\s+", r"\1. ", chunk)
            for part in re.split(r"(?<=[.!?])\s+(?=\d+[.)]\s+)", chunk):
                part = re.sub(r"^\d+[.)]\s+", "", part.strip())
                part = re.sub(r"\s+", " ", part).strip()
                if part:
                    instructions.append(part)

    # Nutrition only when non-zero (0 = not provided upstream).
    # energyValueKcal is whole-recipe kcal upstream (live probe: Halloumi
    # Stroganoff 7205 kcal / 4 servings, macros whole-recipe too; the kJ
    # field is consistent: 1722 kJ == 7205 kcal / 4.184). Dividing by
    # servings gives per-serving kcal — but the values still disagree with
    # Atwater estimates from the macros, so the field semantics are not
    # fully proven against coop.se's rendered per-portion numbers.
    # shortcut: kcal_per_serving = energyValueKcal / servings (guarded >0);
    # upgrade when a recipe exists where API and site per-portion kcal agree
    # under a different formula. energy_value_kj is exposed raw via
    # passthrough below for consumers who need it.
    nutrition: dict[str, Any] = {}
    nutrition_fields = (
        ("protein_gram", "proteinGram", "protein_gram"),
        ("carb_gram", "carbGram", "carb_gram"),
        ("fat_gram", "fatGram", "fat_gram"),
    )
    for public, *keys in nutrition_fields:
        value = _get(d, *keys)
        if isinstance(value, (int, float)) and value:
            nutrition[public] = value
    _kcal_raw = _get(d, "energyValueKcal", "caloriesPerServing", "calories")
    _servings_n = servings if isinstance(servings, (int, float)) and servings and servings > 0 else None
    if _servings_n is None and isinstance(servings, str):
        try:
            _servings_n = parse_servings(servings)
        except ValueError:
            _servings_n = None
    if isinstance(_kcal_raw, (int, float)) and _kcal_raw and _servings_n:
        nutrition["calories_per_serving"] = round(_kcal_raw / _servings_n)
    _climate = _climate_kg(_get(d, "climateImpactKg", "climate_impact_kg"))
    if _climate is not None:
        nutrition["climate_impact_kg"] = _climate

    categories_raw = _get(d, "categories") or []
    flat_categories: list[str] = []
    for entry in categories_raw if isinstance(categories_raw, list) else []:
        if isinstance(entry, str):
            flat_categories.append(entry)
        elif isinstance(entry, dict):
            inner = entry.get("categories")
            if isinstance(inner, list):
                flat_categories.extend(str(i) for i in inner if isinstance(i, str))
            elif isinstance(entry.get("item"), str):
                flat_categories.append(entry["item"])
    # Nested detail form leaks facet group labels ("Typ av rätt", ...) as
    # categories; drop labels there, dedupe everywhere (first casing wins).
    categories = _dedupe_categories(flat_categories, drop_labels=isinstance(categories_raw, list) and any(isinstance(e, dict) for e in categories_raw))

    ext_id = _get(d, "external_id", "externalId", "recipe_id", "id", "recipeId")
    url = safe_coop_url(_get(d, "url") or _get(d, "relativeUrl"), ext_id)
    result: dict[str, Any] = {
        "id": _get(d, "id", "recipe_id", "recipeId"),
        "external_id": _get(d, "externalId", "external_id"),
        "recipe_id": ext_id,
        "name": _get(d, "name", "title") or "",
        "description": _get(d, "description", "preamble", "shortDescription", "longDescription"),
        "url": url,
        "image_url": image,
        "image": image,
        "imageUrl": image,
        "servings": servings,
        "cooking_time_minutes": _parse_minutes_value(_get(d, "cookingTimeMinutes", "cookingTime", "cook_time", "cooking_time")),
        "cook_time": _parse_minutes_value(_get(d, "cookingTimeMinutes", "cookingTime", "cook_time", "cooking_time")),
        "prep_time": _parse_minutes_value(_get(d, "prepTimeMinutes", "preparationTime", "prepTime", "prep_time")),
        "total_time": _parse_minutes_value(_get(d, "totalTimeMinutes", "totalTime", "total_time")),
        "prep_time_minutes": _parse_minutes_value(_get(d, "prepTimeMinutes", "preparationTime", "prepTime", "prep_time")),
        "difficulty": _get(d, "difficulty"),
        "rating": _get(d, "rating", "averageRating", "avgRating", "average_rating"),
        "number_of_votes": _get(d, "numberOfVotes", "number_of_votes"),
        "calories_per_serving": nutrition.get("calories_per_serving"),
        "climate_impact_kg": _climate,
        "categories": categories,
        "instructions": instructions,
        "nutrition": nutrition,
        "ingredients": [ingredient_to_dict(ing) for ing in parse_ingredients(ingredients or [])],
    }
    if ingredient_groups:
        result["ingredient_groups"] = ingredient_groups
    scaled = _get(d, "scaled_ingredients")
    if scaled is not None:
        result["scaled_ingredients"] = [ingredient_to_dict(ing) for ing in parse_ingredients(scaled)]
    # Full API passthrough: every remaining upstream field (climateImpactKg,
    # energyValueKj, saturatedFatGram, saltGram, *Percent, future fields...)
    # snake_cased underneath the curated values above — curated wins on
    # conflict, so converted kcal / split instructions / deduped categories
    # are never clobbered by their raw counterparts.
    merged = _passthrough(d)
    for consumed in ("cooking_instructions", "instructions"):
        merged.pop(consumed, None)  # raw/coerced forms; curated split steps own this
    merged.update(result)
    # Passthrough duplicates must not contradict curated fields: live
    # detail payloads carry numberOfServings=null with the real count in
    # yieldValue, and difficulty only inside nested categories.
    if merged.get("servings") is not None:
        merged["number_of_servings"] = merged["servings"]
    if not merged.get("difficulty"):
        for entry in categories_raw if isinstance(categories_raw, list) else []:
            if isinstance(entry, dict):
                cats = entry.get("categories") or []
                if len(cats) >= 2 and cats[0] == "Svårighetsgrad":
                    merged["difficulty"] = cats[1]
                    break
    if merged.get("total_time") is None:
        cook = merged.get("cooking_time_minutes")
        prep = merged.get("prep_time_minutes")
        if isinstance(cook, (int, float)) or isinstance(prep, (int, float)):
            merged["total_time"] = int(cook or 0) + int(prep or 0)
    return merged


def _require_interpretable(data: dict[str, Any], what: str) -> dict[str, Any]:
    if not data:
        raise CoopAPIError(f"Coop returned no {what} data")
    return data


def _normalize_loyalty_balance(balance: Any) -> dict[str, Any]:
    """Real upstream fields: points, monetaryEarnings (see LoyaltyBalance)."""
    d = _plain(balance)
    if not d:
        raise CoopAPIError("Coop returned no loyalty balance data (check session cookie)")
    groupings = d.get("point_groupings") or d.get("pointGroupings") or []
    available = _get(d, "available_points", "availablePoints")
    if available is None and d.get("total_points") is not None:
        available = d.get("total_points")
    if available is None and d.get("points") is not None:
        available = d.get("points")
    return {
        "total_points": _get(d, "total_points", "totalPoints", "points"),
        "available_points": available,
        # Live balance payload: {points, monetaryWorth} (kr value of points).
        "total_monetary": _get(d, "total_monetary", "totalMonetary", "monetaryWorth", "monetary_worth", "monetaryEarnings", "monetary_earnings"),
        "monetary_earnings": _get(d, "monetaryEarnings", "monetary_earnings"),
        "expiring_points": _get(d, "expiring_points", "expiringPoints"),
        "expiry_date": _get(d, "expiry_date", "expiryDate"),
        "point_groupings": groupings,
    }


def _normalize_loyalty_summary(summary: Any) -> dict[str, Any]:
    """Real upstream fields: monetaryEarnings + pointGroupings (no year/totals)."""
    d = _plain(summary)
    if not d:
        raise CoopAPIError("Coop returned no loyalty summary data (check session cookie)")
    groupings = d.get("point_groupings") or d.get("pointGroupings") or []
    total_points = _get(d, "total_points_earned", "totalPointsEarned", "points_earned")
    if total_points is None and groupings:
        total_points = sum((g.get("points") or 0) for g in groupings if isinstance(g, dict))
    return {
        "year": _get(d, "year"),
        "total_points_earned": total_points,
        "total_points_redeemed": _get(d, "total_points_redeemed", "totalPointsRedeemed"),
        "total_savings_sek": _get(d, "total_savings_sek", "totalSavingsSEK", "monetary_earnings", "monetaryEarnings"),
        "monetary_earnings": _get(d, "monetary_earnings", "monetaryEarnings"),
        "point_groupings": groupings,
    }


def _normalize_loyalty_timeline(timeline: Any) -> dict[str, Any]:
    """Real upstream: bonusProgressMonetary/Points + levels[] (camelCase in dicts)."""
    d = _plain(timeline)
    if not d:
        raise CoopAPIError("Coop returned no loyalty timeline data (check session cookie)")
    levels = []
    for lvl in d.get("levels") or []:
        if isinstance(lvl, dict):
            # Live shape: {fromAmount, toAmount, reward, current, completed,
            # order, rewardLabel, amountCompleted, amountRemaining};
            # coop-api BonusLevel maps these to snake_case already.
            amount_to = lvl.get("amount_to", lvl.get("toAmount", 0.0))
            reward = lvl.get("reward", 0.0)
            levels.append(
                {
                    "id": lvl.get("id") if lvl.get("id") is not None else lvl.get("order"),
                    "label": lvl.get("label") or lvl.get("rewardLabel") or (str(int(reward)) if isinstance(reward, (int, float)) and reward else ""),
                    "current": lvl.get("current") if lvl.get("current") is not None else False,
                    "completed": lvl.get("completed", False),
                    "order": lvl.get("order"),
                    "amount_required": lvl.get("amount_required", lvl.get("amountRequired", lvl.get("fromAmount", 0.0))),
                    "amount_to": amount_to,
                    "amount_completed": lvl.get("amount_completed", lvl.get("amountCompleted", 0.0)),
                    "amount_remaining": lvl.get("amount_remaining", lvl.get("amountRemaining", 0.0)),
                    "reward": reward,
                    "percentage": lvl.get("percentage", 0.0),
                    "monetary_earnings": lvl.get("monetary_earnings", lvl.get("monetaryEarnings", 0.0)),
                }
            )
        else:
            levels.append(_plain(lvl))
    return {
        "bonus_progress_monetary": _get(d, "bonus_progress_monetary", "bonusProgressMonetary") or "",
        "bonus_progress_points": _get(d, "bonus_progress_points", "bonusProgressPoints") or "",
        "levels": levels,
    }


def _normalize_shopping_list(lst: Any) -> dict[str, Any]:
    """Normalize shopping list."""
    if isinstance(lst, dict):
        items = lst.get("items", [])
        list_id = lst.get("id")
        name = lst.get("name")
    else:
        items = getattr(lst, "items", [])
        list_id = getattr(lst, "id", None)
        name = getattr(lst, "name", None)

    if items is None:
        items = []

    return {
        "id": list_id,
        "name": name,
        "items": [_normalize_shopping_list_item(item) for item in items],
        "item_count": len(items),
    }


def _normalize_shopping_list_item(item: Any) -> dict[str, Any]:
    d = _plain(item) if not isinstance(item, dict) else item
    quantity = _get(d, "quantity")
    # Normalize: store as int when it's a whole number (e.g. 3.0 → 3)
    if isinstance(quantity, float) and quantity == int(quantity):
        quantity = int(quantity)
    return {
        "id": _get(d, "id"),
        "name": _get(d, "name"),
        "quantity": quantity,
        "unit": _get(d, "unit"),
        "sorting_group": _get(d, "placement", "sorting_group", "sortingGroup"),
        "is_checked": _get(d, "checked", "is_checked", "isChecked"),
        "recipe_id": _get(d, "recipe_id", "recipeId"),
        "product_id": _get(d, "product_id", "productId"),
    }


def _normalize_personal_offer(offer: Any) -> dict[str, Any]:
    """Normalize personal offer, guaranteeing a display ``title``.

    model_dump() carries identifier/title/offer_data at top level, but older
    dict shapes put the name only in offer_data/raw.offer (and upstream
    itself uses name/heading). Fall back through those so callers never see
    an empty title for a named offer.
    """
    if hasattr(offer, "model_dump"):
        d = offer.model_dump()  # type: ignore[no-any-return]
    elif isinstance(offer, dict):
        d = offer
    else:
        return {}
    if not d.get("title"):
        offer_data = d.get("offer_data") or d.get("offer") or {}
        raw_offer = ((d.get("raw") or {}).get("offer") if isinstance(d.get("raw"), dict) else None) or {}
        d["title"] = (offer_data.get("name") or offer_data.get("title") or offer_data.get("heading") or "") or (raw_offer.get("name") or raw_offer.get("title") or raw_offer.get("heading") or "") or d.get("name") or ""
    if not d.get("identifier"):
        d["identifier"] = d.get("id") or ""
    return d


def _normalize_store(store: Any) -> dict[str, Any]:
    d = _plain(store) if not isinstance(store, dict) else store
    raw = d.get("raw") if isinstance(d.get("raw"), dict) else {}
    merged: dict[str, Any] = {**(raw or {}), **{k: v for k, v in d.items() if v is not None and v != ""}}
    return {
        "id": _get(merged, "id", "storeId"),
        "ledger_account_number": _get(merged, "ledger_account_number", "ledgerAccountNumber", "reskontranummer"),
        "name": _get(merged, "name"),
        "address": _get(merged, "address", "street"),
        "city": _get(merged, "city", "postalCity"),
        "postal_code": _get(merged, "postal_code", "postalCode", "zipCode"),
        "latitude": _get(merged, "latitude", "lat"),
        "longitude": _get(merged, "longitude", "lon"),
        "distance_km": _get(merged, "distance_km", "distanceKm"),
        "concept_name": _get(merged, "concept_name", "conceptName"),
        "url": _get(merged, "url"),
        "is_main_favorite_store": _get(merged, "is_main_favorite_store", "isMainFavoriteStore"),
    }


def _normalize_store_info(info: Any) -> dict[str, Any]:
    """Raise if empty so a bad ledger number isn't reported as success-with-nulls."""
    d = _plain(info) if not isinstance(info, dict) else info
    raw = d.get("raw") if isinstance(d.get("raw"), dict) else {}
    merged: dict[str, Any] = {**(raw or {}), **{k: v for k, v in d.items() if v is not None and v != "" and k != "raw"}}
    if not any(v not in (None, "", 0, 0.0, [], {}) for v in merged.values()):
        raise CoopAPIError("Store not found or Coop returned empty store info (check ledgerAccountNumber)")
    return {
        "id": _get(merged, "id", "storeId"),
        "ledger_account_number": _get(merged, "ledger_account_number", "ledgerAccountNumber", "reskontranummer"),
        "name": _get(merged, "name"),
        "address": _get(merged, "address", "street"),
        "city": _get(merged, "city", "postalCity"),
        "postal_code": _get(merged, "postal_code", "postalCode", "zipCode"),
        "latitude": _get(merged, "latitude", "lat"),
        "longitude": _get(merged, "longitude", "lon"),
        "opening_hours": _get(merged, "opening_hours", "openingHours", "openingHoursRegular") or {},
        "holiday_hours": _get(merged, "holiday_hours", "holidayOpeningHours", "specialOpeningHours") or [],
        "phone": _get(merged, "phone", "telephone"),
        "email": _get(merged, "email"),
        "services": _get(merged, "services", "amenities") or [],
        "concept": _get(merged, "concept", "storeConcept"),
        "store_type": _get(merged, "store_type", "storeType", "type"),
    }


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _normalize_deal(campaign: Any) -> dict[str, Any]:
    """One non-personal deal/campaign. Fields mirror ``Deal.from_dict`` in coop-api."""
    d = _plain(campaign) if not isinstance(campaign, dict) else campaign
    content = _as_dict(d.get("content"))
    price_info = _as_dict(d.get("priceInformation"))
    splash = _as_dict(price_info.get("unifiedSplash"))
    val, unit, tag = splash.get("value", ""), splash.get("unit", ""), splash.get("tag", "")
    price = f"{val} {unit} {tag}".strip() if val else str(price_info.get("price") or price_info.get("discountValue") or "")
    validity = _as_dict(d.get("validity"))
    products = []
    for item in d.get("clusterInteriorOffers") or d.get("clusterItems") or []:
        if not isinstance(item, dict):
            continue
        ic = _as_dict(item.get("content"))
        vol = " ".join(str(p) for p in (ic.get("weightVolume") or item.get("netVolume"), ic.get("netContentUnit")) if p).strip()
        products.append(
            {
                "ean": item.get("externalId") or ic.get("externalId"),
                "name": ic.get("title") or item.get("title"),
                "brand": ic.get("brand"),
                "volume": vol or None,
                "campaign_id": item.get("campaignId") or item.get("id"),
                "image_url": _https_image_url(ic.get("imageUrl") or item.get("image")),
            }
        )
    return {
        "id": _get(d, "id"),
        "campaign_id": _get(d, "campaignId", "id"),
        "name": _get(d, "heading", "title", "name") or content.get("title") or "",
        "brand": content.get("brand") or None,
        "description": content.get("description") or None,
        "price": price or None,
        "is_member_price": bool(price_info.get("isMemberPrice")),
        "comparison_price": price_info.get("comparativePriceText") or price_info.get("enrichedComparisonPrice") or content.get("comparativePriceText") or None,
        # sorting-groups deals carry campaignStartDate/campaignEndDate (verified live)
        "valid_from": _get(d, "campaignStartDate", "validFrom", "startDate") or validity.get("from") or price_info.get("validFrom"),
        "valid_to": _get(d, "campaignEndDate", "validTo", "endDate") or validity.get("to") or price_info.get("validTo"),
        "image_url": _https_image_url(d.get("imageUrl") or content.get("imageUrl") or d.get("image")),
        "products": products,
    }


def _normalize_sorting_group(group: Any, *, with_deals: bool = False) -> dict[str, Any]:
    d = _plain(group) if not isinstance(group, dict) else group
    out: dict[str, Any] = {
        "id": _get(d, "id", "groupId", "sortingGroupId"),
        "name": _get(d, "name", "title", "label"),
        "parent_id": _get(d, "parent_id", "parentId"),
        "sort_order": _get(d, "sort_order", "sortOrder", "order"),
    }
    if with_deals:
        campaigns = d.get("campaigns") or d.get("offers") or d.get("items") or []
        out["deals"] = [_normalize_deal(c) for c in campaigns if isinstance(c, dict)]
    return out


def _gs_section(data: dict[str, Any], key: str) -> dict[str, Any]:
    """Global-search section -> inner {count, items}; top `results` is already flat."""
    section = _as_dict(data.get(key))
    return _as_dict(section.get("results")) or section


def _normalize_global_search_response(data: dict[str, Any]) -> dict[str, Any]:
    """Compact structured view of the real global-search payload (nested sections)."""
    products_sec, stores_sec = _gs_section(data, "results"), _gs_section(data, "storesResults")
    recipes_sec, editorial_sec = _gs_section(data, "recipesResults"), _gs_section(data, "editorialContentResults")
    pointshop_sec, categories_sec, related_sec = _gs_section(data, "pointshopResults"), _gs_section(data, "recipeCategoriesResults"), _gs_section(data, "relatedResults")

    def _count(sec: dict[str, Any]) -> int:
        value = sec.get("count", sec.get("totalCount", 0))
        return int(value) if isinstance(value, (int, float)) else 0

    products = []
    for item in products_sec.get("items") or []:
        if not isinstance(item, dict):
            continue
        price_data = _as_dict(item.get("salesPriceData"))
        products.append(
            {
                "type": item.get("type") or "Product",
                "id": item.get("id"),
                "ean": item.get("ean") or item.get("id"),
                "name": item.get("name") or item.get("title"),
                "manufacturer": item.get("manufacturerName") or item.get("manufacturer"),
                "description": item.get("description") or None,
                "price": price_data.get("b2cPrice", item.get("price")),
                "comparison_price": item.get("comparativePriceText") or item.get("comparisonPrice"),
                "image_url": _https_image_url(item.get("imageUrl") or item.get("image_url")),
                "url": safe_coop_url(item.get("url"), None),
                "campaigns": item.get("campaigns") or item.get("availablePromotions") or [],
            }
        )
    stores = []
    for item in stores_sec.get("items") or []:
        if not isinstance(item, dict):
            continue
        ledger = _store_ledger_str(item.get("ledgerAccountNumber") or item.get("id"))
        stores.append(
            {
                "type": item.get("type") or "StoresEntity",
                "id": item.get("id"),
                "ledger_account_number": ledger or None,
                "name": item.get("name"),
                "city": item.get("city"),
                "address": item.get("address"),
                "postal_code": item.get("zip") or item.get("postalCode"),
                "phone": item.get("phone"),
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "url": safe_coop_url(item.get("url"), None),
            }
        )
    recipes = []
    for item in recipes_sec.get("items") or []:
        if not isinstance(item, dict):
            continue
        recipes.append(
            {
                "type": item.get("type") or "RecipesEntity",
                "id": item.get("id"),
                "name": item.get("name") or item.get("title"),
                "description": item.get("preamble") or item.get("description"),
                "cooking_time": item.get("cooking_time") or item.get("cookingTime"),
                "cooking_time_minutes": _parse_minutes_value(item.get("cooking_time") or item.get("cookingTime")),
                "servings": item.get("yield_value", item.get("yieldValue", item.get("servings"))),
                "servings_unit": item.get("yield_unit"),
                "rating": item.get("average_rating", item.get("averageRating")),
                "number_of_votes": item.get("number_of_votes", item.get("numberOfVotes")),
                "url": safe_coop_url(item.get("url"), item.get("id")),
                "image_url": _https_image_url(item.get("image_url") or item.get("imageUrl")),
                "ingredients": [str(i.get("name")) for i in (item.get("ingredients") or []) if isinstance(i, dict) and i.get("name")] if isinstance(item.get("ingredients"), list) else [],
                "categories": _str_list(item.get("categories")),
            }
        )
    articles = []
    for item in editorial_sec.get("items") or []:
        if not isinstance(item, dict):
            continue
        articles.append(
            {
                "type": item.get("type") or "EditorialContentEntity",
                "id": item.get("id"),
                "title": item.get("headline") or item.get("title") or item.get("name"),
                "name": item.get("name"),
                "description": item.get("preamble") or item.get("description"),
                "published": item.get("published") or item.get("publishedDate"),
                "url": safe_coop_url(item.get("url"), None),
                "image_url": _https_image_url(item.get("imageUrl") or item.get("image_url")),
            }
        )
    pointshop = []
    for item in pointshop_sec.get("items") or []:
        if not isinstance(item, dict):
            continue
        pointshop.append(
            {
                "type": item.get("type") or "PointshopEntity",
                "id": item.get("id"),
                "name": item.get("name") or item.get("headline"),
                "description": item.get("preamble") or item.get("description"),
                "brand": item.get("brand"),
                "points": item.get("pointPrice"),
                "url": safe_coop_url(item.get("url"), None),
                "image_url": _https_image_url(item.get("imageUrl") or item.get("image_url")),
            }
        )
    return {
        "query_used": data.get("queryUsed") or data.get("query", ""),
        "counts": {
            "products": _count(products_sec),
            "stores": _count(stores_sec),
            "recipes": _count(recipes_sec),
            "editorial": _count(editorial_sec),
            "pointshop": _count(pointshop_sec),
            "recipe_categories": _count(categories_sec),
            "related": _count(related_sec),
        },
        "products": products,
        "stores": stores,
        "recipes": recipes,
        "articles": articles,
        "pointshop": pointshop,
        "related_results": [{"type": i.get("type"), "id": i.get("id"), "name": i.get("name") or i.get("title")} for i in (related_sec.get("items") or []) if isinstance(i, dict)],
        "related_queries": [str(i.get("query")) for i in ((_gs_section(data, "relatedQueries")).get("items") or []) if isinstance(i, dict) and i.get("query")],
        "spelling_suggestions": [str(i.get("query") or i.get("suggestion") or i) for i in ((_gs_section(data, "spellingSuggestions")).get("items") or []) if i],
    }


def _normalize_purchase_history(history: Any) -> dict[str, Any]:
    """Normalize purchase history. Wrapper returns ``list[entry.raw]``.

    Live shape per entry: {timestamp, description, descriptionDetails,
    transactionType, transactionTypeId, monetaryValue, id, old}. Map
    those; older guessed keys still accepted. Points/bonus/items are not
    served per purchase upstream (null / [] honestly, not invented).
    """
    if isinstance(history, list):
        purchases = history
    else:
        purchases = getattr(history, "purchases", None) or getattr(history, "entries", None) or (history.get("purchases", []) if isinstance(history, dict) else [])
    out = []
    for p in purchases:
        d = _plain(p) if not isinstance(p, dict) else p
        raw_obj = d.get("raw")
        raw: dict[str, Any] = raw_obj if isinstance(raw_obj, dict) else d
        merged: dict[str, Any] = {**raw, **{k: v for k, v in d.items() if v is not None and v != "" and k != "raw"}}
        date = merged.get("timestamp") or merged.get("date") or merged.get("purchaseDate")
        out.append(
            {
                "date": str(date) if date is not None else None,
                "store_ledger": _get(merged, "store_ledger", "storeLedgerAccountNumber", "ledgerAccountNumber", "storeId", "store_id"),
                "store_name": _get(merged, "store_name", "storeName", "description", "store"),
                "total_amount": _get(merged, "total_amount", "totalAmount", "monetaryValue", "amount"),
                "points_earned": _get(merged, "points_earned", "pointsEarned"),
                "bonus_earned": _get(merged, "bonus_earned", "bonusEarned"),
                "transaction_type": _get(merged, "transaction_type", "transactionType"),
                "description_details": _get(merged, "description_details", "descriptionDetails"),
                "purchase_id": _get(merged, "purchase_id", "id"),
                "items": merged.get("items") or merged.get("products") or [],
            }
        )
    return {"purchases": out}
