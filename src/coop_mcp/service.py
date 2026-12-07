"""Service layer: business logic for the MCP tools."""

from __future__ import annotations

from typing import Any

from .config import COOP_WEBSITE_BASE_URL, SHOPPING_LIST_BASE
from .coop_api import CoopAsyncClient, CoopAPIError
from .ingredient_parser import (
    ingredient_to_dict,
    parse_ingredients,
)
from .ingredient_parser import (
    scale_ingredients as scale_parsed_ingredients,
)
from .security import is_allowed_coop_url

_client: CoopAsyncClient | None = None


def set_client(client: CoopAsyncClient) -> None:
    global _client
    _client = client


def get_client() -> CoopAsyncClient:
    if _client is None:
        raise RuntimeError("Coop API client not configured")
    return _client


# ============================================================
# RECIPE SERVICES
# ============================================================


async def search_recipes(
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
    must: str | list[dict[str, Any]] | None = None,
    should: str | list[dict[str, Any]] | None = None,
    must_not: str | list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Search recipes using the Coop API."""
    client = get_client()
    result = await client.search_recipes(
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
    return _normalize_search_response(result)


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
            recipe_id = int(match.group(1))
            detail = await client.get_recipe_by_id(recipe_id)
        else:
            # Try to extract from other URL patterns
            match = re.search(r"/(\d+)(?:-|$)", url)
            if match:
                recipe_id = int(match.group(1))
                detail = await client.get_recipe_by_id(recipe_id)
            else:
                raise CoopAPIError("Could not extract recipe ID from URL")
    else:
        raise CoopAPIError("Either recipe_id or url must be provided")

    return _normalize_detail_response(detail)


async def get_recipe_ingredients(
    recipe_id: int | str | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    """Get parsed ingredient list for a recipe."""
    client = get_client()

    if recipe_id is not None:
        detail = await client.get_recipe_by_id(recipe_id)
    elif url is not None:
        if not is_allowed_coop_url(url):
            raise CoopAPIError("URL must be a valid Coop recipe URL")
        import re
        match = re.search(r"/recept/(\d+)", url)
        if match:
            recipe_id = int(match.group(1))
            detail = await client.get_recipe_by_id(recipe_id)
        else:
            match = re.search(r"/(\d+)(?:-|$)", url)
            if match:
                recipe_id = int(match.group(1))
                detail = await client.get_recipe_by_id(recipe_id)
            else:
                raise CoopAPIError("Could not extract recipe ID from URL")
    else:
        raise CoopAPIError("Either recipe_id or url must be provided")

    # detail can be a dict or object - get ingredients list from it
    ingredients_list = getattr(detail, "ingredients", None)
    if ingredients_list is None and isinstance(detail, dict):
        ingredients_list = detail.get("ingredients")
    ingredients = parse_ingredients(ingredients_list or [])
    return {
        "recipe_id": getattr(detail, "recipe_id", None) or getattr(detail, "id", None),
        "recipe_name": getattr(detail, "name", ""),
        "servings": getattr(detail, "servings", None),
        "ingredients": [ingredient_to_dict(ing) for ing in ingredients],
    }


async def scale_recipe(
    servings: int,
    url: str | None = None,
    recipe_id: int | str | None = None,
) -> dict[str, Any]:
    """Scale recipe ingredients to different serving count."""
    client = get_client()

    if recipe_id is not None:
        detail = await client.get_recipe_by_id(recipe_id)
    elif url is not None:
        if not is_allowed_coop_url(url):
            raise CoopAPIError("URL must be a valid Coop recipe URL")
        import re
        match = re.search(r"/recept/(\d+)", url)
        if match:
            recipe_id = int(match.group(1))
            detail = await client.get_recipe_by_id(recipe_id)
        else:
            match = re.search(r"/(\d+)(?:-|$)", url)
            if match:
                recipe_id = int(match.group(1))
                detail = await client.get_recipe_by_id(recipe_id)
            else:
                raise CoopAPIError("Could not extract recipe ID from URL")
    else:
        raise CoopAPIError("Either recipe_id or url must be provided")

    original_servings = getattr(detail, "servings", None)
    if original_servings is None and isinstance(detail, dict):
        original_servings = detail.get("servings")
    original_servings = original_servings or 1
    # detail can be a dict or object - get ingredients list from it
    ingredients_list = getattr(detail, "ingredients", None)
    if ingredients_list is None and isinstance(detail, dict):
        ingredients_list = detail.get("ingredients")
    ingredients = parse_ingredients(ingredients_list or [])
    scaled_ingredients = scale_parsed_ingredients(ingredients, original_servings, servings)

    return {
        "recipe_id": getattr(detail, "recipe_id", None) or getattr(detail, "id", None),
        "recipe_name": getattr(detail, "name", ""),
        "original_servings": original_servings,
        "new_servings": servings,
        "ingredients": [ingredient_to_dict(ing) for ing in scaled_ingredients],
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
        # detail can be a dict or object - get ingredients list
        ingredients_list = getattr(detail, "ingredients", None)
        if ingredients_list is None and isinstance(detail, dict):
            ingredients_list = detail.get("ingredients")
        ingredients = parse_ingredients(ingredients_list or [])
        recipes.append({
            "recipe_id": getattr(detail, "recipe_id", None) or getattr(detail, "id", None),
            "name": getattr(detail, "name", ""),
            "description": getattr(detail, "description", ""),
            "image_url": getattr(detail, "image_url", None),
            "servings": getattr(detail, "servings", None),
            "cooking_time_minutes": getattr(detail, "cooking_time_minutes", None),
            "prep_time_minutes": getattr(detail, "prep_time_minutes", None),
            "difficulty": getattr(detail, "difficulty", None),
            "rating": getattr(detail, "rating", None),
            "calories_per_serving": getattr(detail, "calories_per_serving", None),
            "ingredients": [ingredient_to_dict(ing) for ing in ingredients],
        })

    return {"recipes": recipes, "count": len(recipes)}


async def get_recipe_categories() -> dict[str, Any]:
    """Get available recipe categories."""
    client = get_client()
    # Get categories via search with empty query
    result = await client.search_recipes(query="", limit=1)
    categories = result.get("facets", {}).get("category", [])
    return {"categories": [c.get("value") for c in categories if c.get("value")]}


async def get_recipe_filters() -> dict[str, Any]:
    """Get available recipe filter options."""
    client = get_client()
    result = await client.search_recipes(query="", limit=1)
    facets = result.get("facets", {})

    return {
        "categories": [c.get("value") for c in facets.get("category", []) if c.get("value")],
        "meal_types": [c.get("value") for c in facets.get("meal_type", []) if c.get("value")],
        "difficulties": [c.get("value") for c in facets.get("difficulty", []) if c.get("value")],
        "special_diets": [c.get("value") for c in facets.get("special_diet", []) if c.get("value")],
    }


# ============================================================
# LOYALTY SERVICES
# ============================================================


async def get_loyalty_balance() -> dict[str, Any]:
    """Get loyalty balance."""
    client = get_client()
    balance = await client.get_loyalty_balance()
    return _normalize_loyalty_balance(balance)


async def get_loyalty_summary(year: int | None = None) -> dict[str, Any]:
    """Get yearly loyalty summary."""
    client = get_client()
    summary = await client.get_loyalty_summary_yearly()
    return _normalize_loyalty_summary(summary)


async def get_loyalty_timeline(limit: int = 50) -> dict[str, Any]:
    """Get loyalty timeline."""
    client = get_client()
    timeline = await client.get_loyalty_timeline()
    return _normalize_loyalty_timeline(timeline, limit)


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
    product_id: str | None = None,
    product_name: str | None = None,
    quantity: float = 1,
    unit: str | None = None,
    note: str | None = None,
    recipe_id: int | str | None = None,
    ingredient_index: int | None = None,
) -> dict[str, Any]:
    """Add an item to a shopping list."""
    client = get_client()
    result = await client.add_item_to_shopping_list(
        shopping_list_id=shopping_list_id,
        product_id=product_id,
        product_name=product_name,
        quantity=quantity,
        unit=unit,
        note=note,
        recipe_id=recipe_id,
        ingredient_index=ingredient_index,
    )
    return _normalize_shopping_list_item(result)


async def update_shopping_list_item(
    shopping_list_id: str | int,
    item_id: str | int,
    product_id: str | None = None,
    product_name: str | None = None,
    quantity: float | None = None,
    unit: str | None = None,
    note: str | None = None,
    checked: bool | None = None,
) -> dict[str, Any]:
    """Update an item in a shopping list."""
    client = get_client()
    result = await client.update_item_in_shopping_list(
        shopping_list_id=shopping_list_id,
        item_id=item_id,
        product_id=product_id,
        product_name=product_name,
        quantity=quantity,
        unit=unit,
        note=note,
        checked=checked,
    )
    return _normalize_shopping_list_item(result)


async def delete_shopping_list_item(
    shopping_list_id: str | int,
    item_id: str | int,
) -> dict[str, Any]:
    """Delete an item from a shopping list."""
    client = get_client()
    await client.delete_item_from_shopping_list(
        shopping_list_id=shopping_list_id,
        item_id=item_id,
    )
    return {"success": True, "shopping_list_id": shopping_list_id, "item_id": item_id}


async def execute_shopping_list_actions(
    actions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Execute multiple shopping list actions in batch."""
    client = get_client()
    result = await client.execute_shopping_list_actions(actions=actions)
    return {"results": result}


async def add_offer_to_shopping_list(
    shopping_list_id: str | int,
    offer_identifier: str,
) -> dict[str, Any]:
    """Add a personal offer to a shopping list."""
    client = get_client()
    result = await client.add_offer_to_shopping_list(
        shopping_list_id=shopping_list_id,
        offer_identifier=offer_identifier,
    )
    return _normalize_shopping_list_item(result)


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
    if category:
        offers = [o for o in offers if getattr(o, "category", None) == category]
    if store_id:
        offers = [o for o in offers if getattr(o, "store_id", None) == store_id]
    return {"offers": [_normalize_personal_offer(o) for o in offers[:limit]]}


async def activate_offer(identifier: str) -> dict[str, Any]:
    """Activate a personal offer."""
    client = get_client()
    result = await client.activate_offer(identifier=identifier)
    return {"success": True, "offer": _normalize_personal_offer(result)}


async def deactivate_offer(identifier: str) -> dict[str, Any]:
    """Deactivate a personal offer."""
    client = get_client()
    result = await client.activate_offer(identifier=identifier)
    return {"success": True, "offer": _normalize_personal_offer(result)}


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
    radius_km: float = 50,
    limit: int = 20,
) -> dict[str, Any]:
    """Get stores near coordinates."""
    client = get_client()
    stores = await client.get_stores_by_coordinates(
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        limit=limit,
    )
    return {"stores": [_normalize_store(s) for s in stores]}


async def get_store_info(ledger_account_number: str | int) -> dict[str, Any]:
    """Get store info by ledger account number."""
    client = get_client()
    store = await client.get_store_info(ledger_account_number=ledger_account_number)
    return _normalize_store_info(store)


async def get_sorting_groups(store_id: str | int) -> dict[str, Any]:
    """Get sorting groups for a store."""
    client = get_client()
    groups = await client.get_sorting_groups(store_id=store_id)
    return {"sorting_groups": [_normalize_sorting_group(g) for g in groups]}


# ============================================================
# PURCHASE HISTORY SERVICES
# ============================================================


async def get_purchase_history(
    year: int | None = None,
    month: int | None = None,
) -> dict[str, Any]:
    """Get purchase history."""
    client = get_client()
    history = await client.get_purchase_history(year=year, month=month)
    return _normalize_purchase_history(history)


# ============================================================
# NORMALIZATION HELPERS
# ============================================================


def _normalize_search_response(result: dict[str, Any]) -> dict[str, Any]:
    """Normalize search API response."""
    results = result.get("results", result)
    items = results.get("items", [])
    recipes = []
    for item in items:
        recipes.append({
            "recipe_id": item.get("id") or item.get("recipeId"),
            "name": item.get("name") or item.get("title"),
            "description": item.get("description") or item.get("shortDescription"),
            "image_url": item.get("imageUrl") or item.get("image"),
            "url": item.get("url"),
            "servings": item.get("servings") or item.get("numberOfServings"),
            "cooking_time_minutes": item.get("cookingTimeMinutes") or item.get("cookingTime"),
            "prep_time_minutes": item.get("prepTimeMinutes") or item.get("prepTime"),
            "difficulty": item.get("difficulty"),
            "rating": item.get("rating"),
            "category": item.get("category"),
            "meal_type": item.get("mealType") or item.get("mealType"),
        })
    return {
        "recipes": recipes,
        "total": results.get("total") or results.get("totalHits") or results.get("count") or len(recipes),
        "facets": results.get("facets", {}),
    }


def _normalize_detail_response(detail: Any) -> dict[str, Any]:
    """Normalize recipe detail response."""
    from .ingredient_parser import parse_ingredients, ingredient_to_dict

    # detail can be a dict or object - helper to read attributes or keys
    def _get(obj: Any, *names: str, default: Any = None) -> Any:
        for name in names:
            if isinstance(obj, dict) and name in obj:
                return obj[name]
            if hasattr(obj, name):
                return getattr(obj, name)
        return default

    # Get ingredients list from detail (dict or object)
    ingredients_list = _get(detail, "ingredients")
    ingredients = parse_ingredients(ingredients_list or [])

    return {
        "recipe_id": _get(detail, "recipe_id", "id"),
        "name": _get(detail, "name", default=""),
        "description": _get(detail, "description", default=""),
        "image_url": _get(detail, "image_url"),
        "url": _get(detail, "url"),
        "servings": _get(detail, "servings"),
        "cooking_time_minutes": _get(detail, "cooking_time_minutes"),
        "prep_time_minutes": _get(detail, "prep_time_minutes"),
        "difficulty": _get(detail, "difficulty"),
        "rating": _get(detail, "rating"),
        "category": _get(detail, "category"),
        "meal_type": _get(detail, "meal_type"),
        "special_diets": _get(detail, "special_diets"),
        "calories_per_serving": _get(detail, "calories_per_serving"),
        "nutrition": _get(detail, "nutrition"),
        "ingredients": [ingredient_to_dict(ing) for ing in ingredients],
        "instructions": _get(detail, "instructions"),
    }


def _normalize_loyalty_balance(balance: Any) -> dict[str, Any]:
    """Normalize loyalty balance."""
    return {
        "points": getattr(balance, "points", 0),
        "cash_balance": getattr(balance, "cash_balance", 0),
        "tier": getattr(balance, "tier", None),
        "member_since": getattr(balance, "member_since", None),
    }


def _normalize_loyalty_summary(summary: Any) -> dict[str, Any]:
    """Normalize loyalty summary."""
    return {
        "year": getattr(summary, "year", None),
        "total_points_earned": getattr(summary, "total_points_earned", 0),
        "total_points_spent": getattr(summary, "total_points_spent", 0),
        "total_purchases": getattr(summary, "total_purchases", 0),
        "total_spent": getattr(summary, "total_spent", 0),
    }


def _normalize_loyalty_timeline(timeline: Any, limit: int) -> dict[str, Any]:
    """Normalize loyalty timeline."""
    events = getattr(timeline, "events", [])
    return {
        "events": [
            {
                "date": getattr(e, "date", None),
                "type": getattr(e, "type", None),
                "description": getattr(e, "description", None),
                "points": getattr(e, "points", None),
            }
            for e in events[:limit]
        ]
    }


def _normalize_shopping_list(lst: Any) -> dict[str, Any]:
    """Normalize shopping list."""
    return {
        "id": getattr(lst, "id", None) or getattr(lst, "shopping_list_id", None),
        "name": getattr(lst, "name", ""),
        "item_count": getattr(lst, "item_count", 0),
        "checked_count": getattr(lst, "checked_count", 0),
        "created_at": getattr(lst, "created_at", None),
        "updated_at": getattr(lst, "updated_at", None),
        "items": [_normalize_shopping_list_item(item) for item in getattr(lst, "items", [])],
    }


def _normalize_shopping_list_item(item: Any) -> dict[str, Any]:
    """Normalize shopping list item."""
    return {
        "id": getattr(item, "id", None) or getattr(item, "item_id", None),
        "product_id": getattr(item, "product_id", None),
        "product_name": getattr(item, "product_name", None),
        "quantity": getattr(item, "quantity", 1),
        "unit": getattr(item, "unit", None),
        "note": getattr(item, "note", None),
        "checked": getattr(item, "checked", False),
        "recipe_id": getattr(item, "recipe_id", None),
        "ingredient_index": getattr(item, "ingredient_index", None),
        "offer_identifier": getattr(item, "offer_identifier", None),
    }


def _normalize_personal_offer(offer: Any) -> dict[str, Any]:
    """Normalize personal offer."""
    return {
        "identifier": getattr(offer, "identifier", None),
        "title": getattr(offer, "title", None),
        "description": getattr(offer, "description", None),
        "category": getattr(offer, "category", None),
        "store_id": getattr(offer, "store_id", None),
        "discount_percentage": getattr(offer, "discount_percentage", None),
        "valid_from": getattr(offer, "valid_from", None),
        "valid_to": getattr(offer, "valid_to", None),
        "activated": getattr(offer, "activated", False),
        "image_url": getattr(offer, "image_url", None),
    }


def _normalize_store(store: Any) -> dict[str, Any]:
    """Normalize store."""
    return {
        "id": getattr(store, "id", None) or getattr(store, "store_id", None),
        "name": getattr(store, "name", None),
        "address": getattr(store, "address", None),
        "city": getattr(store, "city", None),
        "postal_code": getattr(store, "postal_code", None),
        "latitude": getattr(store, "latitude", None),
        "longitude": getattr(store, "longitude", None),
        "distance_km": getattr(store, "distance_km", None),
        "is_favorite": getattr(store, "is_favorite", False),
    }


def _normalize_store_info(store: Any) -> dict[str, Any]:
    """Normalize store info."""
    return {
        "ledger_account_number": getattr(store, "ledger_account_number", None),
        "name": getattr(store, "name", None),
        "address": getattr(store, "address", None),
        "city": getattr(store, "city", None),
        "postal_code": getattr(store, "postal_code", None),
        "latitude": getattr(store, "latitude", None),
        "longitude": getattr(store, "longitude", None),
        "phone": getattr(store, "phone", None),
        "email": getattr(store, "email", None),
        "opening_hours": getattr(store, "opening_hours", None),
        "services": getattr(store, "services", None),
        "departments": getattr(store, "departments", None),
    }


def _normalize_sorting_group(group: Any) -> dict[str, Any]:
    """Normalize sorting group."""
    return {
        "id": getattr(group, "id", None),
        "name": getattr(group, "name", None),
        "parent_id": getattr(group, "parent_id", None),
        "sort_order": getattr(group, "sort_order", None),
    }


def _normalize_purchase_history(history: Any) -> dict[str, Any]:
    """Normalize purchase history."""
    purchases = getattr(history, "purchases", [])
    return {
        "year": getattr(history, "year", None),
        "month": getattr(history, "month", None),
        "purchases": [
            {
                "date": getattr(p, "date", None),
                "store_name": getattr(p, "store_name", None),
                "store_id": getattr(p, "store_id", None),
                "total_amount": getattr(p, "total_amount", None),
                "items_count": getattr(p, "items_count", None),
                "points_earned": getattr(p, "points_earned", None),
            }
            for p in purchases
        ],
    }