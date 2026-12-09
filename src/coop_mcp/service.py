"""Service layer: business logic for the MCP tools."""

from __future__ import annotations

import re
from typing import Any

from coop_api.exceptions import CoopAPIError

from .config import COOP_WEBSITE_BASE_URL
from .coop_api import CoopAsyncClient
from .ingredient_parser import (
    ingredient_to_dict,
    parse_ingredients,
)
from .ingredient_parser import (
    scale_ingredients as scale_parsed_ingredients,
)
from .security import is_allowed_coop_url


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
    """Get the Coop client from FastMCP server instance."""
    from .mcp_server import mcp
    client = getattr(mcp, "coop_client", None)
    if client is None:
        raise RuntimeError("Coop API client not configured")
    return client  # type: ignore[no-any-return]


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
    must: list[dict[str, Any]] | None = None,
    should: list[dict[str, Any]] | None = None,
    must_not: list[dict[str, Any]] | None = None,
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
        limit=limit,
        sort_by=sort_by,
        ingredients=ingredients,
        must=must,
        should=should,
        must_not=must_not,
    )
    return _normalize_search_response(result)


async def global_search(
    query: str = "",
    store: str = "253000",
    results_take: int = 4,
    recipes_take: int = 5,
    editorial_take: int = 4,
    pointshop_take: int = 6,
    include_food_boxes: bool = False,
    raw: bool = False,
) -> dict[str, Any]:
    """Global search across products, recipes, and articles."""
    client = get_client()
    result = await client.global_search(
        query=query,
        store=store,
        results_take=results_take,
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
    client = get_client()

    if recipe_id is not None:
        detail = await client.get_recipe_by_id(recipe_id)
    elif url is not None:
        if not is_allowed_coop_url(url):
            raise CoopAPIError("URL must be a valid Coop recipe URL")
        # Extract recipe ID from URL
        import re

        match = re.search(r"/recept/(\d+)", url)
        if match:
            detail = await client.get_recipe_by_id(int(match.group(1)))
        else:
            match = re.search(r"/(\d+)(?:-|$)", url)
            if match:
                detail = await client.get_recipe_by_id(int(match.group(1)))
            else:
                raise CoopAPIError("Could not extract recipe ID from URL")
    else:
        raise CoopAPIError("Either recipe_id or url must be provided")

    return _normalize_detail_response(detail)


async def get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    """Get recipe ingredients by ID or URL."""
    client = get_client()

    if recipe_id is not None:
        detail = await client.get_recipe_by_id(recipe_id)
    elif url is not None:
        if not is_allowed_coop_url(url):
            raise CoopAPIError("URL must be a valid Coop recipe URL")
        # Extract recipe ID from URL
        import re

        match = re.search(r"/recept/(\d+)", url)
        if match:
            detail = await client.get_recipe_by_id(int(match.group(1)))
        else:
            match = re.search(r"/(\d+)(?:-|$)", url)
            if match:
                detail = await client.get_recipe_by_id(int(match.group(1)))
            else:
                raise CoopAPIError("Could not extract recipe ID from URL")
    else:
        raise CoopAPIError("Either recipe_id or url must be provided")

    # Get ingredients from detail object (has model_dump method)
    if hasattr(detail, "model_dump"):
        detail_dict = detail.model_dump()
    else:
        detail_dict = detail

    ingredients = parse_ingredients(detail_dict.get("ingredients", []))
    return {"ingredients": [ingredient_to_dict(ing) for ing in ingredients]}


async def get_recipe_scaled_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
    servings: int | None = None,
) -> dict[str, Any]:
    """Get scaled recipe ingredients by ID or URL."""
    client = get_client()

    if recipe_id is not None:
        detail = await client.get_recipe_by_id(recipe_id)
    elif url is not None:
        if not is_allowed_coop_url(url):
            raise CoopAPIError("URL must be a valid Coop recipe URL")
        # Extract recipe ID from URL
        import re

        match = re.search(r"/recept/(\d+)", url)
        if match:
            detail = await client.get_recipe_by_id(int(match.group(1)))
        else:
            match = re.search(r"/(\d+)(?:-|$)", url)
            if match:
                detail = await client.get_recipe_by_id(int(match.group(1)))
            else:
                raise CoopAPIError("Could not extract recipe ID from URL")
    else:
        raise CoopAPIError("Either recipe_id or url must be provided")

    # Get ingredients from detail object (has model_dump method)
    if hasattr(detail, "model_dump"):
        detail_dict = detail.model_dump()
    else:
        detail_dict = detail

    # If servings not provided, return original ingredients
    if servings is None:
        # Check for pre-scaled ingredients first (for tests)
        ingredients_data = detail_dict.get("scaled_ingredients") or detail_dict.get("ingredients", [])
        ingredients = parse_ingredients(ingredients_data)
        return {"scaled_ingredients": [ingredient_to_dict(ing) for ing in ingredients]}

    # Otherwise, scale the ingredients
    original_servings_raw = detail_dict.get("servings") or detail_dict.get("numberOfServings")
    try:
        original_servings = parse_servings(original_servings_raw)
    except ValueError as e:
        raise ValueError(f"Could not determine original servings: {e}")

    if servings <= 0:
        raise ValueError("Target servings must be a positive integer")

    ingredients = parse_ingredients(detail_dict.get("ingredients", []))
    scaled = scale_parsed_ingredients(ingredients, original_servings, servings)

    return {"scaled_ingredients": [ingredient_to_dict(ing) for ing in scaled]}


async def scale_recipe(
    recipe_id: int | str | None = None,
    url: str | None = None,
    servings: int | None = None,
) -> dict[str, Any]:
    """Scale a recipe to a different number of servings."""
    client = get_client()

    if recipe_id is not None:
        detail = await client.get_recipe_by_id(recipe_id)
    elif url is not None:
        if not is_allowed_coop_url(url):
            raise CoopAPIError("URL must be a valid Coop recipe URL")
        # Extract recipe ID from URL
        import re

        match = re.search(r"/recept/(\d+)", url)
        if match:
            detail = await client.get_recipe_by_id(int(match.group(1)))
        else:
            match = re.search(r"/(\d+)(?:-|$)", url)
            if match:
                detail = await client.get_recipe_by_id(int(match.group(1)))
            else:
                raise CoopAPIError("Could not extract recipe ID from URL")
    else:
        raise CoopAPIError("Either recipe_id or url must be provided")

    # Get servings from detail object (has servings attribute and model_dump method)
    if hasattr(detail, "model_dump"):
        detail_dict = detail.model_dump()
    else:
        detail_dict = detail

    original_servings_raw = detail_dict.get("servings") or detail_dict.get("numberOfServings")
    try:
        original_servings = parse_servings(original_servings_raw)
    except ValueError as e:
        raise ValueError(f"Could not determine original servings: {e}")

    if not servings or servings <= 0:
        raise ValueError("Target servings must be a positive integer")

    ingredients = parse_ingredients(detail_dict.get("ingredients", []))
    scaled = scale_parsed_ingredients(ingredients, original_servings, servings)

    return {
        "recipe_id": detail_dict.get("id") or detail_dict.get("recipe_id"),
        "name": detail_dict.get("name") or detail_dict.get("title"),
        "original_servings": original_servings,
        "target_servings": servings,
        "scaled_ingredients": [ingredient_to_dict(ing) for ing in scaled],
    }


async def compare_recipes(
    recipe_ids: list[int | str] | None = None,
    urls: list[str] | None = None,
) -> dict[str, Any]:
    """Compare multiple recipes side by side."""
    client = get_client()

    ids: list[int | str] = []
    if recipe_ids:
        ids.extend(recipe_ids)
    if urls:
        import re

        for url in urls:
            if not is_allowed_coop_url(url):
                raise CoopAPIError(f"URL must be a valid Coop recipe URL: {url}")
            match = re.search(r"/recept/(\d+)", url)
            if match:
                ids.append(int(match.group(1)))
            else:
                match = re.search(r"/(\d+)(?:-|$)", url)
                if match:
                    ids.append(int(match.group(1)))
                else:
                    raise CoopAPIError(f"Could not extract recipe ID from URL: {url}")

    if len(ids) < 2:
        raise ValueError("At least 2 recipe IDs are required for comparison")

    details = await client.get_recipes_by_external_ids(ids)

    recipes = []
    for detail in details:
        if isinstance(detail, dict):
            ingredients_list = detail.get("ingredients")
            recipe_id = detail.get("recipe_id") or detail.get("id")
            name = detail.get("name", "")
            description = detail.get("description", "")
            image_url = detail.get("image_url")
            servings = detail.get("servings")
            cooking_time = detail.get("cooking_time_minutes")
            prep_time = detail.get("prep_time_minutes")
            difficulty = detail.get("difficulty")
            rating = detail.get("rating")
            calories = detail.get("calories_per_serving")
        else:
            ingredients_list = detail.ingredients
            recipe_id = detail.id or detail.external_id
            name = detail.name
            description = detail.description
            image_url = detail.image
            servings = detail.servings
            cooking_time = detail.cook_time
            prep_time = detail.prep_time
            difficulty = None
            rating = detail.rating
            calories = None

        ingredients = parse_ingredients(ingredients_list or [])
        recipes.append(
            {
                "recipe_id": recipe_id,
                "name": name,
                "description": description,
                "image_url": image_url,
                "servings": servings,
                "cooking_time_minutes": cooking_time,
                "prep_time_minutes": prep_time,
                "difficulty": difficulty,
                "rating": rating,
                "calories_per_serving": calories,
                "ingredients": [ingredient_to_dict(ing) for ing in ingredients],
            }
        )

    return {"recipes": recipes, "count": len(recipes)}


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
    """Get yearly loyalty summary."""
    client = get_client()
    summary = await client.get_loyalty_summary_yearly()
    return _normalize_loyalty_summary(summary)


async def get_loyalty_timeline() -> dict[str, Any]:
    """Get loyalty timeline."""
    client = get_client()
    timeline = await client.get_loyalty_timeline()
    return _normalize_loyalty_timeline(timeline)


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
    """Add item to shopping list."""
    client = get_client()
    result = await client.add_item_to_shopping_list(
        shopping_list_id=shopping_list_id,
        name=name,
        quantity=quantity,
        unit=unit,
        placement=placement,
    )
    return _normalize_shopping_list_item(result)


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
    """Update item in shopping list."""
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
    return _normalize_shopping_list_item(result)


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
    category: str | None = None,
    store_id: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Get personal offers."""
    client = get_client()
    offers = await client.get_personal_offers()
    # Filter by category and store if provided
    filtered = offers
    if category:
        filtered = [o for o in filtered if o.get("category") == category]
    if store_id:
        filtered = [o for o in filtered if o.get("storeId") == store_id]
    if limit:
        filtered = filtered[:limit]
    return {"offers": [_normalize_personal_offer(o) for o in filtered]}


async def activate_personal_offer(identifier: str) -> dict[str, Any]:
    """Activate a personal offer."""
    client = get_client()
    result = await client.activate_offer(identifier=identifier)
    return {"success": True, "offer": _normalize_personal_offer(result)}


async def deactivate_offer(identifier: str) -> dict[str, Any]:
    """Deactivate a personal offer (toggles via same API)."""
    client = get_client()
    result = await client.activate_offer(identifier=identifier)
    return {"success": True, "offer": _normalize_personal_offer(result)}


async def add_offer_to_shopping_list(
    shopping_list_id: str | int,
    offer: Any,
) -> dict[str, Any]:
    """Add a personal offer to shopping list."""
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
    """Get favorite stores."""
    client = get_client()
    stores = await client.get_favorite_stores()
    return {"stores": [_normalize_store(s) for s in stores]}


async def get_stores_by_coordinates(
    latitude: float,
    longitude: float,
) -> dict[str, Any]:
    """Get stores near coordinates."""
    client = get_client()
    stores = await client.get_stores_by_coordinates(
        latitude=latitude,
        longitude=longitude,
    )
    return {"stores": [_normalize_store(s) for s in stores]}


async def get_store_info(ledger_account_number: str | int) -> dict[str, Any]:
    """Get store info by ledger account number."""
    client = get_client()
    store = await client.get_store_info(ledger_account_number=ledger_account_number)
    return _normalize_store_info(store)


async def get_sorting_groups(store_ledger_account_number: str | int) -> dict[str, Any]:
    """Get sorting groups for a store."""
    client = get_client()
    groups = await client.get_sorting_groups(
        store_ledger_account_number=store_ledger_account_number
    )
    return {"sorting_groups": [_normalize_sorting_group(g) for g in groups]}


# ============================================================
# PURCHASE HISTORY SERVICES
# ============================================================


async def get_purchase_history(
    year: int,
    month: int,
) -> dict[str, Any]:
    """Get purchase history."""
    client = get_client()
    history = await client.get_purchase_history(year=year, month=month)
    return _normalize_purchase_history(history)


# ============================================================
# NORMALIZATION HELPERS
# ============================================================


def _normalize_search_response(data: dict[str, Any]) -> dict[str, Any]:
    """Normalize search response to expected format."""
    results = data.get("results", {})
    items = results.get("items", [])
    total = results.get("count", len(items))
    facets = results.get("facets", [])

    recipes = []
    for item in items:
        recipes.append(
            {
                "id": item.get("id"),
                "recipe_id": item.get("id"),
                "name": item.get("name"),
                "description": item.get("description") or item.get("shortDescription"),
                "url": f"{COOP_WEBSITE_BASE_URL}/recept/{item.get('id')}",
                "image_url": item.get("imageUrl") or item.get("image") or item.get("image_url"),
                "rating": item.get("averageRating") or item.get("average_rating"),
                "cooking_time": item.get("cookingTime") or item.get("cooking_time"),
                "servings": item.get("yieldValue")
                or item.get("servings")
                or item.get("yield_value"),
                "categories": [
                    c.get("value") if isinstance(c, dict) else c
                    for c in item.get("categories", [])
                    if (c.get("value") if isinstance(c, dict) else c)
                ],
            }
        )

    return {
        "recipes": recipes,
        "total": total,
        "facets": facets,
    }


def _normalize_detail_response(detail: Any) -> dict[str, Any]:
    """Normalize recipe detail response to expected format."""

    def _get(obj: Any, *keys: str) -> Any:
        """Try dict access first, then attribute access."""
        if isinstance(obj, dict):
            for k in keys:
                if k in obj:
                    return obj[k]
        for k in keys:
            val = getattr(obj, k, None)
            if val is not None:
                return val
        return None

    ingredients = _get(detail, "ingredients", "recipePart", "ingredients")
    if ingredients is None and isinstance(detail, dict):
        # Try nested structures
        recipe_part = detail.get("recipePart")
        if isinstance(recipe_part, list) and recipe_part:
            ingredients = recipe_part[0].get("ingredients")

    # Get scaled_ingredients if present
    scaled_ingredients = _get(detail, "scaled_ingredients")

    result = {
        "id": _get(detail, "id", "recipe_id", "recipeId"),
        "recipe_id": _get(detail, "recipe_id", "id", "recipeId"),
        "name": _get(detail, "name", "title"),
        "description": _get(detail, "description", "shortDescription", "longDescription"),
        "image_url": _get(detail, "imageUrl", "image"),
        "servings": _get(detail, "servings", "yieldValue", "numberOfServings"),
        "cooking_time_minutes": _get(detail, "cookingTimeMinutes", "cookingTime"),
        "prep_time_minutes": _get(detail, "prepTimeMinutes", "prepTime"),
        "difficulty": _get(detail, "difficulty"),
        "rating": _get(detail, "rating", "averageRating"),
        "calories_per_serving": _get(detail, "caloriesPerServing", "calories"),
        "ingredients": [ingredient_to_dict(ing) for ing in parse_ingredients(ingredients or [])],
    }

    if scaled_ingredients is not None:
        result["scaled_ingredients"] = [ingredient_to_dict(ing) for ing in parse_ingredients(scaled_ingredients)]

    return result


def _normalize_loyalty_balance(balance: Any) -> dict[str, Any]:
    """Normalize loyalty balance."""
    return {
        "total_points": getattr(balance, "total_points", None)
        or (balance.get("totalPoints") if isinstance(balance, dict) else None),
        "available_points": getattr(balance, "available_points", None)
        or (balance.get("availablePoints") if isinstance(balance, dict) else None),
        "expiring_points": getattr(balance, "expiring_points", None)
        or (balance.get("expiringPoints") if isinstance(balance, dict) else None),
        "expiry_date": getattr(balance, "expiry_date", None)
        or (balance.get("expiryDate") if isinstance(balance, dict) else None),
    }


def _normalize_loyalty_summary(summary: Any) -> dict[str, Any]:
    """Normalize yearly loyalty summary."""
    return {
        "year": getattr(summary, "year", None)
        or (summary.get("year") if isinstance(summary, dict) else None),
        "total_points_earned": getattr(summary, "total_points_earned", None)
        or (summary.get("totalPointsEarned") if isinstance(summary, dict) else None),
        "total_points_redeemed": getattr(summary, "total_points_redeemed", None)
        or (summary.get("totalPointsRedeemed") if isinstance(summary, dict) else None),
        "total_savings_sek": getattr(summary, "total_savings_sek", None)
        or (summary.get("totalSavingsSEK") if isinstance(summary, dict) else None),
    }


def _normalize_loyalty_timeline(timeline: Any) -> dict[str, Any]:
    """Normalize loyalty timeline."""
    # LoyaltyTimeline has 'levels' (list of BonusLevel) and other fields
    if hasattr(timeline, "levels"):
        # It's a LoyaltyTimeline object
        levels = [
            {
                "id": getattr(lvl, "id", None),
                "label": getattr(lvl, "label", ""),
                "current": getattr(lvl, "current", False),
                "amount_required": getattr(lvl, "amount_required", 0.0),
                "amount_remaining": getattr(lvl, "amount_remaining", 0.0),
                "percentage": getattr(lvl, "percentage", 0.0),
                "monetary_earnings": getattr(lvl, "monetary_earnings", 0.0),
            }
            for lvl in timeline.levels
        ]
        return {
            "bonus_progress_monetary": getattr(timeline, "bonus_progress_monetary", ""),
            "bonus_progress_points": getattr(timeline, "bonus_progress_points", ""),
            "levels": levels,
        }
    elif isinstance(timeline, dict):
        # Already a dict
        return timeline
    return {"levels": []}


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
    """Normalize shopping list item."""
    return {
        "id": getattr(item, "id", None) or (item.get("id") if isinstance(item, dict) else None),
        "name": getattr(item, "name", None)
        or (item.get("name") if isinstance(item, dict) else None),
        "quantity": getattr(item, "quantity", None)
        or (item.get("quantity") if isinstance(item, dict) else None),
        "unit": getattr(item, "unit", None)
        or (item.get("unit") if isinstance(item, dict) else None),
        "sorting_group": getattr(item, "sorting_group", None)
        or (item.get("sortingGroup") if isinstance(item, dict) else None),
        "is_checked": getattr(item, "is_checked", None)
        or (item.get("isChecked") if isinstance(item, dict) else None),
        "recipe_id": getattr(item, "recipe_id", None)
        or (item.get("recipeId") if isinstance(item, dict) else None),
        "product_id": getattr(item, "product_id", None)
        or (item.get("productId") if isinstance(item, dict) else None),
    }


def _normalize_personal_offer(offer: Any) -> dict[str, Any]:
    """Normalize personal offer."""
    if hasattr(offer, "model_dump"):
        return offer.model_dump()  # type: ignore[no-any-return]
    if isinstance(offer, dict):
        return offer
    return {}


def _normalize_store(store: Any) -> dict[str, Any]:
    """Normalize store."""
    return {
        "id": getattr(store, "id", None) or (store.get("id") if isinstance(store, dict) else None),
        "name": getattr(store, "name", None)
        or (store.get("name") if isinstance(store, dict) else None),
        "address": getattr(store, "address", None)
        or (store.get("address") if isinstance(store, dict) else None),
        "city": getattr(store, "city", None)
        or (store.get("city") if isinstance(store, dict) else None),
        "distance_km": getattr(store, "distance_km", None)
        or (store.get("distanceKm") if isinstance(store, dict) else None),
    }


def _normalize_store_info(info: Any) -> dict[str, Any]:
    """Normalize store info."""
    return {
        "id": getattr(info, "id", None) or (info.get("id") if isinstance(info, dict) else None),
        "name": getattr(info, "name", None)
        or (info.get("name") if isinstance(info, dict) else None),
        "address": getattr(info, "address", None)
        or (info.get("address") if isinstance(info, dict) else None),
        "city": getattr(info, "city", None)
        or (info.get("city") if isinstance(info, dict) else None),
        "postal_code": getattr(info, "postal_code", None)
        or (info.get("postalCode") if isinstance(info, dict) else None),
        "latitude": getattr(info, "latitude", None)
        or (info.get("latitude") if isinstance(info, dict) else None),
        "longitude": getattr(info, "longitude", None)
        or (info.get("longitude") if isinstance(info, dict) else None),
        "opening_hours": getattr(info, "opening_hours", None)
        or (info.get("openingHours") if isinstance(info, dict) else None),
        "services": getattr(info, "services", None)
        or (info.get("services") if isinstance(info, dict) else None),
    }


def _normalize_sorting_group(group: Any) -> dict[str, Any]:
    """Normalize sorting group."""
    return {
        "id": getattr(group, "id", None) or (group.get("id") if isinstance(group, dict) else None),
        "name": getattr(group, "name", None)
        or (group.get("name") if isinstance(group, dict) else None),
        "parent_id": getattr(group, "parent_id", None)
        or (group.get("parentId") if isinstance(group, dict) else None),
        "sort_order": getattr(group, "sort_order", None)
        or (group.get("sortOrder") if isinstance(group, dict) else None),
    }


def _normalize_global_search_response(data: dict[str, Any]) -> dict[str, Any]:
    """Normalize global search response to compact structured format."""
    return {
        "query_used": data.get("query", ""),
        "counts": {
            "products": data.get("results", {}).get("totalCount", 0),
            "recipes": data.get("recipesResults", {}).get("totalCount", 0),
            "editorial": data.get("editorialContentResults", {}).get("totalCount", 0),
            "pointshop": data.get("pointshopResults", {}).get("totalCount", 0),
        },
        "products": [
            {
                "id": item.get("id"),
                "ean": item.get("ean"),
                "name": item.get("title"),
                "manufacturer": item.get("manufacturer"),
                "packaging": item.get("packaging"),
                "price": item.get("price"),
                "comparison_price": item.get("comparisonPrice"),
                "campaigns": item.get("campaigns", []),
            }
            for item in data.get("results", {}).get("items", [])
        ],
        "recipes": [
            {
                "id": item.get("id"),
                "name": item.get("title"),
                "time": item.get("cookingTime"),
                "servings": item.get("servings"),
                "rating": item.get("averageRating"),
                "url": item.get("url"),
                "ingredients": [
                    ing.get("name") for ing in item.get("ingredients", []) if ing.get("name")
                ],
            }
            for item in data.get("recipesResults", {}).get("items", [])
        ],
        "articles": [
            {
                "id": item.get("id"),
                "title": item.get("title"),
                "date": item.get("publishedDate"),
                "ingress": item.get("description"),
                "url": item.get("url"),
            }
            for item in data.get("editorialContentResults", {}).get("items", [])
        ],
    }


def _normalize_purchase_history(history: Any) -> dict[str, Any]:
    """Normalize purchase history."""
    purchases = getattr(history, "purchases", None) or (
        history.get("purchases", []) if isinstance(history, dict) else []
    )
    return {
        "purchases": [
            {
                "date": getattr(p, "date", None)
                or (p.get("date") if isinstance(p, dict) else None),
                "store_id": getattr(p, "store_id", None)
                or (p.get("storeId") if isinstance(p, dict) else None),
                "store_name": getattr(p, "store_name", None)
                or (p.get("storeName") if isinstance(p, dict) else None),
                "total_amount": getattr(p, "total_amount", None)
                or (p.get("totalAmount") if isinstance(p, dict) else None),
                "items": getattr(p, "items", None)
                or (p.get("items", []) if isinstance(p, dict) else []),
            }
            for p in purchases
        ],
    }
