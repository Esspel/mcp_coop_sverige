"""Service layer: business logic for the MCP tools."""

from __future__ import annotations

from typing import Any

from .config import COOP_WEBSITE_BASE_URL
from .coop_api import CoopAPIClient
from .ingredient_parser import (
    ingredient_to_dict,
    parse_ingredients,
)
from .ingredient_parser import (
    scale_ingredients as scale_parsed_ingredients,
)
from .security import is_allowed_coop_url

_client: CoopAPIClient | None = None


def set_client(client: CoopAPIClient) -> None:
    global _client
    _client = client


def get_client() -> CoopAPIClient:
    if _client is None:
        raise RuntimeError("Coop API client not configured")
    return _client


def _parse_json_filters(
    maybe_json: str | list[dict[str, Any]] | None,
    field_name: str,
) -> list[dict[str, Any]] | None:
    """Parse JSON string from UI text inputs into Python dicts.

    The UI sends Must/Should/MustNot as JSON strings from text inputs.
    This handles both already-parsed dicts (from MCP tool) and raw strings (from UI).
    """
    if maybe_json is None or maybe_json == '':
        return None
    # If it's already a list, return as-is (called from MCP tool)
    if isinstance(maybe_json, list):
        return maybe_json
    # Try to parse as JSON
    import json
    try:
        parsed = json.loads(maybe_json)
        if isinstance(parsed, list):
            return parsed
        # If it's a dict wrapped in a list
        if isinstance(parsed, dict):
            return [parsed]
        return None
    except (json.JSONDecodeError, ValueError):
        # If parsing fails, return None (client will use empty filters)
        return None


def search_recipes(
    query: str | None = None,
    ingredients: list[str] | None = None,
    category: str | None = None,
    meal_type: str | None = None,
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
    """Search recipes and return a bounded, structured result.

    Supports all Coop API search filters:
    - query: Free text search (max 200 chars)
    - ingredients: List of ingredient names to include (OR logic, applied locally)
    - category: Recipe category to filter by (e.g., "Pannkakor", "Middag")
    - meal_type: Meal type (e.g., "Middag", "Frukost", "Brunch", "Efterrätt")
    - difficulty: Difficulty level ("Enkel", "Snabb")
    - max_time_minutes: Maximum cooking time in minutes (applied locally)
    - min_rating: Minimum average rating (applied locally)
    - special_diet: Special diets (e.g., "Vegetariskt", "Veganskt", "Glutenfritt")
    - limit: Maximum results to return (1-50, default 10)
    - sort_by: Sort order (not supported by API, noted in metadata)
    - must: ALL conditions must be satisfied (AND). Sent to API.
    - should: AT LEAST ONE condition must be satisfied (OR). Applied locally.
    - must_not: NO condition must be satisfied (NOT). Applied locally.
    """
    from .config import MAX_LIMIT, MIN_LIMIT

    # Validate inputs
    if query is not None and len(query) > 200:
        query = query[:200]
    if limit is not None:
        if limit < MIN_LIMIT:
            limit = MIN_LIMIT
        elif limit > MAX_LIMIT:
            limit = MAX_LIMIT
    else:
        limit = 10  # Default

    # Parse JSON filter strings from UI text inputs
    must_parsed = _parse_json_filters(must, 'must')
    should_parsed = _parse_json_filters(should, 'should')
    must_not_parsed = _parse_json_filters(must_not, 'must_not')

    client = get_client()
    data = client.search(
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
        must=must_parsed,
        should=should_parsed,
        must_not=must_not_parsed,
    )
    results = data.get("results") or {}
    items = results.get("items") or []
    total = results.get("count")
    available = client.get_all_categories()

    # Return items with URL normalized to absolute URL (search API returns relative paths)
    # Note: The search API's 'id' field IS the externalId used by the detail API.
    # The detail API returns both 'id' (internal) and 'externalId' (same as search id).
    # We use 'id' as the canonical identifier throughout the system.
    return {
        "total": total,
        "returned": len(items),
        "items": [
            {
                "id": item.get("id"),  # Canonical ID (externalId) - use this for all API calls
                "name": item.get("name"),
                "description": item.get("preamble")
                or item.get("description")
                or item.get("alternative_title"),
                "url": _full_url(item.get("url")),
                "image": item.get("image_url"),
                "rating": item.get("average_rating"),
                "cooking_time": item.get("cooking_time"),
                "servings": item.get("yield_value"),
                "categories": item.get("categories"),
            }
            for item in items
        ],
        "categories": available,
        "filter_metadata": data.get("_meta", {}),
    }


def get_recipe_categories() -> dict[str, Any]:
    """Get all available recipe categories from Coop API facets."""
    client = get_client()
    categories = client.get_all_categories()
    return {"categories": categories}


def get_recipe_filters() -> dict[str, Any]:
    """Get available filter values and metadata from Coop API facets."""
    client = get_client()
    filter_metadata = client.get_filter_metadata()
    return {"filters": filter_metadata}


def get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
    target_servings: int | None = None,
) -> dict[str, Any]:
    """Get structured ingredients for a recipe, with optional scaling.

    Args:
        recipe_id: Recipe ID from Coop API (search result id or externalId)
        url: Full URL to a Coop recipe page (alternative to recipe_id)
        target_servings: Scale ingredients to this number of servings

    Returns:
        Recipe name, original servings, ingredient groups, and structured ingredients
        with original and optionally scaled quantities.
    """
    # Get full recipe data first
    recipe = get_recipe(url=url, recipe_id=recipe_id)

    # Extract ingredients from recipe
    raw_ingredients = recipe.get("ingredients", [])
    ingredient_groups = recipe.get("ingredient_groups", [])
    original_servings = recipe.get("servings")

    # Parse ingredients using the robust Swedish parser
    parsed_ingredients = parse_ingredients(raw_ingredients)

    # Scale if target servings provided and we have original servings
    scaled_ingredients = None
    if target_servings is not None and original_servings is not None and original_servings > 0:
        scaled_ingredients = scale_parsed_ingredients(
            parsed_ingredients, original_servings, target_servings
        )

    # Build result
    result = {
        "recipe_name": recipe.get("name"),
        "original_servings": original_servings,
        "target_servings": target_servings,
        "ingredient_groups": ingredient_groups,
        "ingredients": [
            ingredient_to_dict(parsed, scaled)
            for parsed, scaled in zip(parsed_ingredients, scaled_ingredients or [])
        ],
        "scaled": scaled_ingredients is not None,
    }

    return result


def _full_url(url: str | None) -> str | None:
    """Turn a relative API url (e.g. '/recept/foo/') into an absolute one."""
    if url and url.startswith("/"):
        return COOP_WEBSITE_BASE_URL + url
    return url


def get_recipe(url: str | None = None, recipe_id: int | str | None = None) -> dict[str, Any]:
    """Get a full recipe by verified URL or recipe ID.

    Args:
        url: Full URL to a Coop recipe page (or relative path from search).
        recipe_id: Recipe ID to fetch from detail API.

    Returns:
        Normalized recipe data with ingredients, instructions, nutrition, etc.
    """
    if url is not None:
        url = _full_url(url)
        if url is None:
            raise ValueError("Invalid URL")
        if not is_allowed_coop_url(url):
            raise ValueError(f"URL not allowed: {url}")
        return _recipe_from_url(url)

    if recipe_id is not None:
        return _recipe_from_detail_api(int(recipe_id))

    raise ValueError("Either url or recipe_id must be provided")


def _recipe_from_url(url: str) -> dict[str, Any]:
    """Fallback: fetch a recipe page and parse JSON-LD.

    Note: Coop no longer embeds JSON-LD in recipe pages, so this returns
    a minimal response with just the URL. Use recipe_id for full data.
    """
    client = get_client()
    # Extract id from the URL path if possible
    # URL format: https://www.coop.se/recept/<slug>/
    # Fall back to minimal response with the URL
    from .jsonld_parser import fetch_recipe_page, normalize_recipe, parse_recipe_json_ld

    try:
        html = fetch_recipe_page(url, client._client)
        recipes = parse_recipe_json_ld(html)
        if recipes:
            return normalize_recipe(recipes[0])
    except Exception:
        pass
    # Return minimal structure if page fetch fails
    return {
        "url": url,
        "name": "Unknown Recipe",
        "id": None,
        "ingredients": [],
        "instructions": [],
    }


def _recipe_from_detail_api(recipe_id: int) -> dict[str, Any]:
    """Fetch recipe via Coop's dedicated detail endpoint."""
    client = get_client()
    detail = client.get_recipe_by_id(recipe_id)
    return _normalize_detail_response(detail)


def scale_recipe(
    url: str | None = None,
    servings: int | None = None,
    recipe_id: int | str | None = None,
) -> dict[str, Any]:
    """Scale a recipe's ingredients to a target number of servings.

    Args:
        url: URL of the Coop recipe page (from search results). Can be None
        if recipe_id is provided.
        servings: Target number of servings (positive integer).
        recipe_id: Optional recipe ID (externalId) for direct lookup via
                   Coop's detail API, bypassing HTML parsing.

    Returns:
        Dict with 'original_servings', 'target_servings', 'recipe_name',
        'ingredient_groups', 'instructions', and 'scaled_ingredients'.
        Instructions are NOT modified - only ingredient quantities are scaled.
    """
    if servings is None or servings <= 0:
        raise ValueError("servings must be a positive integer")

    if recipe_id is None:
        raise ValueError("Either url or recipe_id must be provided")

    # Get full recipe with structured ingredients (using the same data from API)
    recipe = get_recipe(recipe_id=recipe_id)

    original_servings = recipe.get("servings", 4) or 4
    raw_ingredients = recipe.get("ingredients", [])
    ingredient_groups = recipe.get("ingredient_groups", [])
    instructions = recipe.get("instructions", [])

    # Parse ingredients using the robust Swedish parser
    parsed_ingredients = parse_ingredients(raw_ingredients)

    # Scale ingredients - only numeric quantities are scaled
    scaled_ingredients = scale_parsed_ingredients(parsed_ingredients, original_servings, servings)

    # Build scaled ingredient groups by mapping scaled ingredients back to their groups
    # This preserves the group structure while using scaled quantities
    scaled_ingredient_groups = []
    scaled_idx = 0
    for group in ingredient_groups:
        group_ingredients = group.get("ingredients", [])
        scaled_group_ingredients = []
        for _ in group_ingredients:
            if scaled_idx < len(scaled_ingredients):
                parsed = parsed_ingredients[scaled_idx]
                scaled = scaled_ingredients[scaled_idx]
                scaled_group_ingredients.append(ingredient_to_dict(parsed, scaled))
                scaled_idx += 1
        if scaled_group_ingredients:
            scaled_ingredient_groups.append({
                "name": group.get("name", ""),
                "ingredients": scaled_group_ingredients,
            })

    # Build result with structured output - return both original and scaled
    return {
        "original_servings": original_servings,
        "target_servings": servings,
        "recipe_name": recipe.get("name"),
        "ingredient_groups": ingredient_groups,
        "scaled_ingredient_groups": scaled_ingredient_groups,  # NEW: grouped scaled ingredients
        "instructions": instructions,  # Instructions are NOT modified
        "scaled_ingredients": [
            ingredient_to_dict(parsed, scaled)
            for parsed, scaled in zip(parsed_ingredients, scaled_ingredients)
        ],
    }


def compare_recipes(
    urls: list[str] | None = None,
    external_ids: list[int | str] | None = None,
) -> dict[str, Any]:
    """Compare multiple recipes side by side.

    Extracts comparable information from each recipe.

    Args:
        urls: List of Coop recipe page URLs (from search results).
        external_ids: Alternative list of recipe external IDs to fetch directly
                     via Coop's detail API. This is more efficient.

    Returns:
        Dict with 'recipes' list containing name, ingredients, and differences,
        plus comparison summary of common properties and differences.
    """
    recipes_data: list[dict[str, Any]] = []

    # Fetch by ids if we have them
    if external_ids:
        client = get_client()
        # Fetch each recipe individually (batch endpoint doesn't support comma-separated IDs)
        for ext_id in external_ids:
            try:
                detail = client.get_recipe_by_id(int(ext_id))
                if isinstance(detail, dict):
                    recipes_data.append(_normalize_detail_response(detail))
            except Exception as e:
                recipes_data.append({
                    "id": ext_id,
                    "name": f"Error loading recipe {ext_id}",
                    "error": str(e),
                })

    # If we only have URLs, we'd need to fetch each one (less efficient)
    if not external_ids and urls:
        for url in urls:
            # Note: this will use HTML parsing fallback, which is slow
            rec = get_recipe(url=url)
            recipes_data.append(rec)

    # Build comparison view
    result_recipes = []
    for rec in recipes_data:
        if rec.get("error"):
            result_recipes.append(rec)
            continue

        # Get ingredient names for comparison
        ingredient_names = sorted({i.get("name") for i in rec.get("ingredients") or []})

        result_recipes.append({
            "id": rec.get("id"),
            "name": rec.get("name"),
            "description": rec.get("description"),
            "url": rec.get("url"),
            "image": rec.get("image"),
            "rating": rec.get("rating"),
            "ingredients_count": len(ingredient_names),
            "servings": rec.get("servings"),
            "prep_time": rec.get("prep_time"),
            "cook_time": rec.get("cook_time"),
            "total_time": rec.get("total_time"),
            "categories": rec.get("categories"),
            "difficulty": rec.get("difficulty"),
            "nutrition": {
                "protein_gram": rec.get("protein_gram"),
                "carb_gram": rec.get("carb_gram"),
                "fat_gram": rec.get("fat_gram"),
            } if any(
                v is not None
                for v in [rec.get("protein_gram"), rec.get("carb_gram"), rec.get("fat_gram")]
            )
            else None,
            "error": None,
        })

    # Build comparison summary
    successful_recipes = [r for r in result_recipes if not r.get("error")]
    comparison_summary = {}
    if len(successful_recipes) >= 2:
        comparison_summary = _build_comparison_summary(successful_recipes)

    return {
        "recipes": result_recipes,
        "total": len(result_recipes),
        "comparison": comparison_summary,
    }


def _normalize_nutrition(val: Any) -> float | None:
    """Normalize a nutrition value: convert 0.0 to None (API uses 0 for missing data)."""
    if val is None:
        return None
    try:
        f = float(val)
        return None if f == 0.0 else f
    except (ValueError, TypeError):
        return None


def _build_comparison_summary(recipes: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a comparison summary highlighting common properties and differences."""
    summary: dict[str, Any] = {
        "common": {},
        "differences": {},
    }

    # Fields to compare
    fields_to_compare = [
        ("servings", "portions"),
        ("cook_time", "tillagningstid"),
        ("prep_time", "förberedelsetid"),
        ("total_time", "total tid"),
        ("rating", "betyg"),
        ("ingredients_count", "antal ingredienser"),
        ("categories", "kategorier"),
        ("difficulty", "svårighetsgrad"),
    ]

    for field_key, field_label in fields_to_compare:
        values = []
        for rec in recipes:
            val = rec.get(field_key)
            if val is not None:
                values.append(val)

        if len(values) == len(recipes):
            # All recipes have this field - check if they're all the same
            if all(v == values[0] for v in values):
                summary["common"][field_label] = values[0]
            else:
                summary["differences"][field_label] = {
                    rec.get("name", f"Recept {i+1}"): v
                    for i, (rec, v) in enumerate(zip(recipes, values))
                }
        elif values:
            # Some recipes have this field, some don't
            summary["differences"][field_label] = {
                rec.get("name", f"Recept {i+1}"): rec.get(field_key)
                for i, rec in enumerate(recipes)
            }

    # Compare nutrition if available
    nutrition_fields = ["protein_gram", "carb_gram", "fat_gram"]
    nutrition_labels = ["protein (g)", "kolhydrater (g)", "fett (g)"]
    for field_key, field_label in zip(nutrition_fields, nutrition_labels):
        values = []
        for rec in recipes:
            nut = rec.get("nutrition")
            val = nut.get(field_key) if nut else None
            if val is not None:
                values.append(val)

        if len(values) == len(recipes):
            if all(v == values[0] for v in values):
                summary["common"][field_label] = values[0]
            else:
                summary["differences"][field_label] = {
                    rec.get("name", f"Recept {i+1}"): (rec.get("nutrition") or {}).get(field_key)
                    for i, rec in enumerate(recipes)
                }
        elif values:
            summary["differences"][field_label] = {
                rec.get("name", f"Recept {i+1}"): (rec.get("nutrition") or {}).get(field_key)
                for i, rec in enumerate(recipes)
            }

    return summary


def _normalize_detail_response(detail: dict[str, Any]) -> dict[str, Any]:
    """Normalize a Coop recipe detail response into the standard recipe model.

    This is the SINGLE source of truth for recipe normalization.
    Used by get_recipe, get_recipe_ingredients, scale_recipe, and compare_recipes.
    """
    # Extract parts and ingredients
    parts = detail.get("recipePart") or []
    all_ingredients = []
    for part in parts:
        for ing in part.get("ingredients") or []:
            # Preserve structured object with all fields for the parser
            all_ingredients.append({
                "name": ing.get("name"),
                "quantity": ing.get("quantity", ""),
                "unit": ing.get("unit", ""),
                "prefix": ing.get("prefix", ""),
            })

    # Extract cooking instructions (may be HTML from coop.se)
    raw_instructions = detail.get("cookingInstructions") or ""
    if isinstance(raw_instructions, str):
        import re
        # First, replace <p> tags with newlines to preserve step separation
        raw_instructions = re.sub(r"</?p>", "\n", raw_instructions)
        # Remove other HTML tags
        raw_instructions = re.sub(r"<[^>]+>", "", raw_instructions)

    # Split into steps (rough heuristic: split on newlines or numbered lists)
    steps = [
        s.strip()
        for s in re.split(r"[\n]+", raw_instructions)
        if s.strip() and s.strip() != "<p>"
    ]
    if not steps:
        steps = [raw_instructions] if raw_instructions else []

    # Use yield_value as fallback for servings when numberOfServings is null
    servings = detail.get("numberOfServings") or detail.get("yieldValue") or 4

    # Use externalId as the canonical ID (this is what search returns and what detail API accepts)
    canonical_id = detail.get("externalId") or detail.get("id")

    return {
        "id": canonical_id,
        "name": detail.get("name"),
        "description": detail.get("preamble") or detail.get("alternativeTitle"),
        "url": detail.get("url"),
        "image": detail.get("imageUrl"),
        "rating": detail.get("avgRating"),
        "servings": servings,
        "categories": detail.get("categories", []),
        "ingredients": all_ingredients,
        "instructions": steps,
        "prep_time": detail.get("preparationTime"),
        "cook_time": detail.get("cookingTime"),
        "total_time": detail.get("totalTime"),
        "oven_temp": detail.get("ovenTemperature"),
        "yield_value": detail.get("yieldValue"),
        "yield_unit": detail.get("yieldUnit"),
        # Normalize nutrition: API returns 0.0 for missing values, convert to None
        # (climateImpactKg correctly uses null for missing)
        "protein_gram": _normalize_nutrition(detail.get("proteinGram")),
        "carb_gram": _normalize_nutrition(detail.get("carbGram")),
        "fat_gram": _normalize_nutrition(detail.get("fatGram")),
        # Preserve ingredient groups from the detail API
        "ingredient_groups": [
            {"name": part.get("name", ""), "ingredients": part.get("ingredients", [])}
            for part in parts
        ],
    }


def _parse_detail_recipe(detail: dict[str, Any]) -> dict[str, Any]:
    """Parse a Coop recipe detail response into normalized form.

    DEPRECATED: Use _normalize_detail_response instead. Kept for backward compatibility.
    """
    return _normalize_detail_response(detail)
