"""JSON-LD parsing for Coop recipe pages.

Extracts Recipe JSON-LD from recipe pages (single object, list, or @graph)
and normalizes the fields we need: ingredients, instructions, servings,
author, publisher, images, nutrition, times.
"""

from __future__ import annotations

import json
import re
from html import unescape
from typing import Any

import httpx
from bs4 import BeautifulSoup

from .config import HTTP_TIMEOUT
from .security import is_allowed_coop_url

_YIELD_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)")


class RecipePageError(Exception):
    """Raised when a recipe page cannot be fetched or parsed."""


def fetch_recipe_page(url: str, http_client: httpx.Client | None = None) -> str:
    """Fetch the HTML of a recipe page, restricted to trusted Coop domains."""
    if not is_allowed_coop_url(url):
        raise RecipePageError(f"URL is not allowed: {url}")
    client = http_client or httpx.Client(timeout=HTTP_TIMEOUT)
    try:
        response = client.get(url)
        response.raise_for_status()
        return response.text
    finally:
        if http_client is None:
            client.close()


def _extract_json_ld_nodes(html: str) -> list[Any]:
    """Extract and flatten all JSON-LD nodes from script[type=application/ld+json]."""
    soup = BeautifulSoup(html, "html.parser")
    nodes: list[Any] = []
    for script in soup.find_all("script", type="application/ld+json"):
        text = script.string or script.get_text()
        if not text or not text.strip():
            continue
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise RecipePageError(f"Invalid JSON-LD: {exc}") from exc
        nodes.extend(_flatten_json_ld(data))
    return nodes


def _flatten_json_ld(data: Any) -> list[Any]:
    """Flatten lists and @graph into a flat list of node dicts."""
    if isinstance(data, list):
        out: list[Any] = []
        for item in data:
            out.extend(_flatten_json_ld(item))
        return out
    if isinstance(data, dict):
        if isinstance(data.get("@graph"), list):
            out = []
            for item in data["@graph"]:
                out.extend(_flatten_json_ld(item))
            return out
        return [data]
    return []


def _is_recipe(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    types = node.get("@type", [])
    if isinstance(types, str):
        types = [types]
    return "Recipe" in types


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = unescape(value).strip()
        return text or None
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        text = " ".join(v for v in value if v).strip()
        return text or None
    if isinstance(value, dict):
        return _clean_text(value.get("name"))
    return None




def _step_texts(node: dict[str, Any]) -> list[str]:
    """Extract instruction texts in order (HowToSection / HowToStep, and bare step lists)."""
    steps: list[str] = []

    def walk_item(item: Any) -> None:
        if isinstance(item, dict):
            if "text" in item:
                text = _clean_text(item.get("text"))
                if text:
                    steps.append(text)
            if "itemListElement" in item and isinstance(item["itemListElement"], list):
                for sub in item["itemListElement"]:
                    walk_item(sub)

    def walk_list(items: Any) -> None:
        if not isinstance(items, list):
            return
        for item in items:
            walk_item(item)

    instructions = node.get("recipeInstructions")
    if isinstance(instructions, dict):
        walk_item(instructions)
    elif isinstance(instructions, list):
        walk_list(instructions)
    return steps


def _ingredient_texts(node: dict[str, Any]) -> list[str]:
    ingredients: list[str] = []
    raw = node.get("recipeIngredient", [])
    if not isinstance(raw, list):
        if isinstance(raw, str):
            raw = [raw]
        else:
            return ingredients
    for item in raw:
        if isinstance(item, str):
            text = item.strip()
            if text:
                ingredients.append(text)
        elif isinstance(item, dict):
            text = _clean_text(item.get("text") or item.get("item"))
            if text:
                ingredients.append(text)
    return ingredients


def _servings(node: dict[str, Any]) -> int | None:
    yield_value = node.get("recipeYield")
    if isinstance(yield_value, (int, float)):
        return int(yield_value)
    if isinstance(yield_value, str):
        match = _YIELD_RE.match(yield_value)
        if match:
            try:
                return int(float(match.group(1)))
            except (TypeError, ValueError):
                return None
    return None


def _extract_nutrition(node: dict[str, Any]) -> dict[str, Any] | None:
    """Extract nutrition information if present."""
    nutrition = node.get("nutritionInformation")
    if not nutrition or not isinstance(nutrition, dict):
        return None

    result: dict[str, Any] = {}
    for key in [
        "calories",
        "fatContent",
        "carbohydrateContent",
        "proteinContent",
        "fiberContent",
        "sugarContent",
        "sodiumContent",
        "energyKJ",
    ]:
        value = nutrition.get(key)
        if value is not None:
            result[key] = value

    return result if result else None


def _parse_iso8601_duration_to_minutes(value: Any) -> int | None:
    """Parse ISO 8601 duration (PT15M, PT1H30M) to minutes.

    Returns minutes as integer, or None if parsing fails.
    """
    if not isinstance(value, str):
        return None

    value = value.strip()
    if not value:
        return None

    # Handle PT15M format (just minutes)
    match = re.match(r"^PT(\d+)M$", value)
    if match:
        return int(match.group(1))

    # Handle PT1H30M format (hours and minutes)
    match = re.match(r"^PT(\d+)H(\d+)M$", value)
    if match:
        hours = int(match.group(1))
        minutes = int(match.group(2))
        return hours * 60 + minutes

    # Handle PT30M format (just minutes, no PT prefix handling)
    # Already handled above

    # Handle just minutes without PT prefix (e.g., "30 min")
    # This is a fallback - normally durations have PT prefix
    match = re.match(r"^(\d+)\s*min$", value, re.IGNORECASE)
    if match:
        return int(match.group(1))

    return None


def normalize_recipe(node: dict[str, Any]) -> dict[str, Any]:
    """Normalize a Recipe JSON-LD node into a flat structure."""
    recipe: dict[str, Any] = {
        "name": _clean_text(node.get("name")),
        "servings": _servings(node),
        "ingredients": _ingredient_texts(node),
        "instructions": _step_texts(node),
    }

    # Author
    author = node.get("author")
    if isinstance(author, dict):
        recipe["author"] = {
            "name": _clean_text(author.get("name")),
            "jobTitle": _clean_text(author.get("jobTitle")),
        }
    elif isinstance(author, list):
        recipe["author"] = [
            {"name": _clean_text(a.get("name")) if isinstance(a, dict) else None}
            for a in author
            if isinstance(a, dict)
        ]
    elif author:
        recipe["author"] = {"name": _clean_text(author)}

    # Publisher
    publisher = node.get("publisher")
    if isinstance(publisher, dict):
        recipe["publisher"] = {"name": _clean_text(publisher.get("name"))}

    # Image(s)
    images = node.get("image")
    if isinstance(images, str):
        recipe["image"] = _clean_text(images)
    elif isinstance(images, list):
        recipe["image"] = [_clean_text(i) or i for i in images if isinstance(i, (str, dict))]

    # Times (convert ISO 8601 duration to minutes)
    if "totalTime" in node:
        recipe["total_time_minutes"] = _parse_iso8601_duration_to_minutes(node["totalTime"])
    if "prepTime" in node:
        recipe["prep_time_minutes"] = _parse_iso8601_duration_to_minutes(node["prepTime"])
    if "cookTime" in node:
        recipe["cook_time_minutes"] = _parse_iso8601_duration_to_minutes(node["cookTime"])

    # Preserve original time strings for reference
    for key in ("totalTime", "prepTime", "cookTime"):
        if key in node:
            recipe[key] = node[key]

    # Difficulty
    if "cookDifficulty" in node:
        recipe["difficulty"] = _clean_text(node["cookDifficulty"])

    # Publish date
    if "datePublished" in node:
        recipe["datePublished"] = _clean_text(node["datePublished"])

    # Description
    if "description" in node:
        recipe["description"] = _clean_text(node["description"])

    # Keywords
    if "keywords" in node:
        recipe["keywords"] = _clean_text(node["keywords"])

    # Category
    if "recipeCategory" in node:
        recipe["category"] = _clean_text(node["recipeCategory"])

    # Nutrition
    nutrition = _extract_nutrition(node)
    if nutrition:
        recipe["nutrition"] = nutrition

    # Rating
    if "aggregateRating" in node:
        rating = node["aggregateRating"]
        if isinstance(rating, dict):
            recipe["rating"] = {
                "ratingValue": rating.get("ratingValue"),
                "reviewCount": rating.get("reviewCount"),
            }

    # Ingredient groups/sections
    if "recipeIngredient" in node:
        # Already handled in _ingredient_texts, but we can also preserve structured version
        pass

    return recipe

    # Publish date
    if "datePublished" in node:
        recipe["datePublished"] = _clean_text(node["datePublished"])

    # Description
    if "description" in node:
        recipe["description"] = _clean_text(node["description"])

    # Keywords
    if "keywords" in node:
        recipe["keywords"] = _clean_text(node["keywords"])

    # Category
    if "recipeCategory" in node:
        recipe["category"] = _clean_text(node["recipeCategory"])

    # Nutrition
    nutrition = _extract_nutrition(node)
    if nutrition:
        recipe["nutrition"] = nutrition

    return recipe


def parse_recipe_json_ld(html: str) -> list[dict[str, Any]]:
    """Parse recipe JSON-LD from an HTML page; returns normalized Recipe dicts."""
    nodes = _extract_json_ld_nodes(html)
    recipes = [n for n in nodes if _is_recipe(n)]
    return [normalize_recipe(n) for n in recipes]