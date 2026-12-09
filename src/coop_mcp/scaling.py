"""Portion scaling for recipes."""

from __future__ import annotations

import re
from typing import Any


def parse_quantity(text: str) -> tuple[float | None, bool]:
    """Parse a leading quantity from an ingredient string.

    Returns (value, scalable) where value is the numeric multiplier of the
    original quantity, or (None, False) when the quantity cannot be parsed.
    """
    text = text.strip()
    if not text:
        return None, False

    # Try mixed number first: "3 1/2"
    m = re.match(r"^(\d+)\s+(\d+)/(\d+)\s*(.*)$", text)
    if m:
        try:
            whole = int(m.group(1))
            num = int(m.group(2))
            den = int(m.group(3))
            if den == 0:
                return None, False
            return whole + num / den, True
        except ValueError:
            pass

    # Try fraction: "1/2"
    m = re.match(r"^(\d+)/(\d+)\s*(.*)$", text)
    if m:
        try:
            num = int(m.group(1))
            den = int(m.group(2))
            if den == 0:
                return None, False
            return num / den, True
        except ValueError:
            pass

    # Try decimal with comma: "0,5"
    m = re.match(r"^([0-9]+,[0-9]+)\s*(.*)$", text)
    if m:
        try:
            return float(m.group(1).replace(",", ".")), True
        except ValueError:
            pass

    # Try decimal with dot: "1.5"
    m = re.match(r"^([0-9]+\.[0-9]+)\s*(.*)$", text)
    if m:
        try:
            return float(m.group(1)), True
        except ValueError:
            pass

    # Try whole number: "6"
    m = re.match(r"^(\d+)\s*(.*)$", text)
    if m:
        try:
            return float(m.group(1)), True
        except ValueError:
            pass

    return None, False


def parse_servings(value: int | float | str | None) -> int | None:
    """Parse servings value to integer.

    Accepts:
        - int/float: used directly
        - str containing a number: extracts first number (e.g., "4 portioner" -> 4)
        - None or invalid: returns None

    Args:
        value: The servings value from the recipe API

    Returns:
        Integer number of servings, or None if cannot be parsed
    """
    if value is None:
        return None

    if isinstance(value, (int, float)):
        if value <= 0:
            return None
        return int(value)

    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None

        # Extract first number from string (handles "4 portioner", "10 stycken", "Ca 6 portioner")
        match = re.search(r"(\d+(?:[.,]\d+)?)", value.replace(",", "."))
        if match:
            try:
                parsed = float(match.group(1))
                if parsed <= 0:
                    return None
                return int(parsed)
            except ValueError:
                pass

    return None


def scale_ingredients(
    ingredients: list[str], original_servings: int | float | str | None, target_servings: int
) -> list[dict[str, Any]]:
    """Scale ingredient list.

    Returns a list of dicts: {"original": str, "scaled": str, "scalable": bool}.
    When original_servings is None or cannot be parsed, the ingredients are returned unchanged.
    """
    # Parse servings if it's a string or other type
    parsed_servings = parse_servings(original_servings)

    result: list[dict[str, Any]] = []
    if parsed_servings is None or parsed_servings <= 0:
        for ing in ingredients:
            result.append({"original": ing, "scaled": ing, "scalable": False})
        return result

    factor = target_servings / parsed_servings
    for ing in ingredients:
        value, scalable = parse_quantity(ing)
        if scalable and value is not None:
            new_value = value * factor
            new_qty = _format_quantity(new_value)
            scaled_text = _replace_leading_quantity(ing, new_qty)
            result.append({"original": ing, "scaled": scaled_text, "scalable": True})
        else:
            result.append({"original": ing, "scaled": ing, "scalable": False})
    return result


def _format_quantity(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _replace_leading_quantity(text: str, new_qty: str) -> str:
    """Replace the leading quantity in text with a new quantity."""
    text = text.strip()

    # Mixed number: "3 1/2 dl havregryn"
    m = re.match(r"^(\d+)\s+(\d+)/(\d+)\s+(.*)$", text)
    if m:
        rest = m.group(4)
        return new_qty + " " + rest if rest else new_qty

    # Fraction: "1/2 tsk salt"
    m = re.match(r"^(\d+)/(\d+)\s+(.*)$", text)
    if m:
        rest = m.group(3)
        return new_qty + " " + rest if rest else new_qty

    # Decimal with comma: "0,5 dl"
    m = re.match(r"^([0-9]+,[0-9]+)\s+(.*)$", text)
    if m:
        rest = m.group(2)
        return new_qty + " " + rest if rest else new_qty

    # Decimal with dot: "1.5 kg"
    m = re.match(r"^([0-9]+\.[0-9]+)\s+(.*)$", text)
    if m:
        rest = m.group(2)
        return new_qty + " " + rest if rest else new_qty

    # Whole number with unit: "6 dl havredryck"
    m = re.match(r"^(\d+)\s+(.*)$", text)
    if m:
        rest = m.group(2)
        return new_qty + " " + rest if rest else new_qty

    return text


def scale_recipe(
    ingredients: list[str], original_servings: int | None, target_servings: int
) -> list[dict[str, Any]]:
    """Convenience wrapper around scale_ingredients."""
    return scale_ingredients(ingredients, original_servings, target_servings)
