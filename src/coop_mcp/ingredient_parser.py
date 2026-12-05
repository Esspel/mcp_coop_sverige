"""Swedish ingredient quantity parser.

Parses Swedish ingredient text into structured data with quantity, unit, and name.
Handles fractions, decimals, ranges, and non-numeric quantities.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class ParsedIngredient:
    """Structured ingredient with parsed quantity information."""
    original_text: str
    name: str
    quantity_min: float | None = None
    quantity_max: float | None = None
    unit: str | None = None
    prefix: str | None = None  # e.g., "ca", "cirka", "ungefär"
    scalable: bool = False


# Swedish number words to numeric values
SWEDISH_NUMBERS = {
    "en": 1, "ett": 1,
    "två": 2, "tva": 2,
    "tre": 3,
    "fyra": 4,
    "fem": 5,
    "sex": 6,
    "sju": 7,
    "åtta": 8, "atta": 8,
    "nio": 9,
    "tio": 10,
    "elva": 11,
    "tolv": 12,
    "tretton": 13,
    "fjorton": 14,
    "femton": 15,
    "sexton": 16,
    "sjutton": 17,
    "arton": 18,
    "nitton": 19,
    "tjugo": 20,
    "trettio": 30,
    "fyrtio": 40,
    "femtio": 50,
    "sextio": 60,
    "sjuttio": 70,
    "åttio": 80, "attio": 80,
    "nittio": 90,
    "hundra": 100,
    "ett par": 2,
    "en nypa": None,  # Non-numeric
    "några": None,
    "flera": None,
}

# Common Swedish units
SWEDISH_UNITS = {
    # Volume
    "dl", "cl", "ml", "l", "liter",
    "tsk", "tsp", "msk", "tbsp",
    "kopp", "koppar",
    "glas", "glas",
    # Weight
    "g", "gram", "kg", "kilogram", "hg", "hektogram",
    # Count
    "st", "styck", "stycken",
    "paket", "pak",
    "burk", "burkar",
    "påse", "påsar",
    "flaska", "flaskor",
    # Other
    "knippe", "knippor",
    "skiva", "skivor",
    "bit", "bitar",
    "portion", "portioner",
}


def _parse_number_word(text: str) -> float | None:
    """Parse Swedish number words to numeric value."""
    text = text.lower().strip()

    # Handle compound numbers like "tjugofem" (25)
    if text in SWEDISH_NUMBERS:
        return SWEDISH_NUMBERS[text]

    # Handle "ett par" -> 2
    if text in ("ett par", "ettpar"):
        return 2.0

    # Handle multi-word expressions like "en nypa" (a pinch)
    if text in ("en nypa", "nypa"):
        return 1.0  # Treat as 1 portion

    # Handle compound numbers
    parts = text.replace("-", " ").split()
    total = 0
    has_value = False
    for part in parts:
        if part in SWEDISH_NUMBERS:
            val = SWEDISH_NUMBERS[part]
            if val is not None:
                total += val
                has_value = True

    return total if has_value else None


def _parse_quantity(text: str) -> tuple[float | None, float | None, str | None, str | None, str | None]:
    """Parse quantity from ingredient text.

    Returns (min_qty, max_qty, unit, prefix, name) where:
    - min_qty: minimum quantity (or single quantity if not a range)
    - max_qty: maximum quantity (None if not a range)
    - unit: the unit of measurement
    - prefix: any prefix like "ca", "cirka", "ungefär"
    - name: the ingredient name (without unit)
    """
    text = text.strip()
    if not text:
        return None, None, None, None, None

    # Pattern for prefix like "ca", "cirka", "ungefär", "cirka"
    prefix_match = re.match(r"^(ca|cirka|ungefär|cirka\.?)\s+(.+)$", text, re.IGNORECASE)
    prefix = None
    if prefix_match:
        prefix = prefix_match.group(1).lower()
        text = prefix_match.group(2).strip()

    # Pattern for range: "1-2", "1–2", "1 till 2", "1- 2"
    range_match = re.match(
        r"^(\d+(?:[,.]\d+)?|\d+/\d+|\d+\s+\d+/\d+)\s*[-–—]\s*(\d+(?:[,.]\d+)?|\d+/\d+|\d+\s+\d+/\d+)\s*(.*)$",
        text
    )
    if range_match:
        min_str, max_str, rest = range_match.groups()
        min_val = _parse_single_quantity(min_str)
        max_val = _parse_single_quantity(max_str)
        unit = None
        name = rest.strip() if rest else None
        if name:
            words = name.split()
            if words and words[0].lower() in SWEDISH_UNITS:
                unit = words[0]
                name = " ".join(words[1:])
        return min_val, max_val, unit, prefix, name

    # Pattern for "1 till 2" range
    range_match2 = re.match(
        r"^(\d+(?:[,.]\d+)?|\d+/\d+|\d+\s+\d+/\d+)\s+till\s+(\d+(?:[,.]\d+)?|\d+/\d+|\d+\s+\d+/\d+)\s*(.*)$",
        text, re.IGNORECASE
    )
    if range_match2:
        min_str, max_str, rest = range_match2.groups()
        min_val = _parse_single_quantity(min_str)
        max_val = _parse_single_quantity(max_str)
        unit = None
        name = rest.strip() if rest else None
        if name:
            words = name.split()
            if words and words[0].lower() in SWEDISH_UNITS:
                unit = words[0]
                name = " ".join(words[1:])
        return min_val, max_val, unit, prefix, name

    # Single quantity with optional unit
    return _parse_single_quantity_with_unit(text, prefix)


def _parse_single_quantity_with_unit(text: str, prefix: str | None) -> tuple[float | None, float | None, str | None, str | None, str | None]:
    """Parse single quantity with unit from text."""
    text = text.strip()
    if not text:
        return None, None, None, None, None

    # Try mixed number: "3 1/2 dl"
    mixed_match = re.match(r"^(\d+)\s+(\d+)/(\d+)\s*(.*)$", text)
    if mixed_match:
        whole = int(mixed_match.group(1))
        num = int(mixed_match.group(2))
        den = int(mixed_match.group(3))
        if den != 0:
            value = whole + num / den
            rest = mixed_match.group(4).strip() if mixed_match.group(4) else None
            unit = None
            name = rest
            if rest:
                words = rest.split()
                if words and words[0].lower() in SWEDISH_UNITS:
                    unit = words[0]
                    name = " ".join(words[1:])
            return value, None, unit, prefix, name

    # Try fraction: "1/2 dl"
    frac_match = re.match(r"^(\d+)/(\d+)\s*(.*)$", text)
    if frac_match:
        num = int(frac_match.group(1))
        den = int(frac_match.group(2))
        if den != 0:
            value = num / den
            rest = frac_match.group(3).strip() if frac_match.group(3) else None
            unit = None
            name = rest
            if rest:
                words = rest.split()
                if words and words[0].lower() in SWEDISH_UNITS:
                    unit = words[0]
                    name = " ".join(words[1:])
            return value, None, unit, prefix, name

    # Try decimal with comma: "0,5 dl"
    comma_match = re.match(r"^([0-9]+,[0-9]+)\s*(.*)$", text)
    if comma_match:
        value = float(comma_match.group(1).replace(",", "."))
        rest = comma_match.group(2).strip() if comma_match.group(2) else None
        unit = None
        name = rest
        if rest:
            words = rest.split()
            if words and words[0].lower() in SWEDISH_UNITS:
                unit = words[0]
                name = " ".join(words[1:])
        return value, None, unit, prefix, name

    # Try decimal with dot: "1.5 dl"
    dot_match = re.match(r"^([0-9]+\.[0-9]+)\s*(.*)$", text)
    if dot_match:
        value = float(dot_match.group(1))
        rest = dot_match.group(2).strip() if dot_match.group(2) else None
        unit = None
        name = rest
        if rest:
            words = rest.split()
            if words and words[0].lower() in SWEDISH_UNITS:
                unit = words[0]
                name = " ".join(words[1:])
        return value, None, unit, prefix, name

    # Try whole number: "6 dl"
    whole_match = re.match(r"^(\d+)\s*(.*)$", text)
    if whole_match:
        value = float(whole_match.group(1))
        rest = whole_match.group(2).strip() if whole_match.group(2) else None
        unit = None
        name = rest
        if rest:
            words = rest.split()
            if words and words[0].lower() in SWEDISH_UNITS:
                unit = words[0]
                name = " ".join(words[1:])
        return value, None, unit, prefix, name

    # Try Swedish number words: "en dl", "två msk", "ett par ägg"
    # Check known number words explicitly - one or two words
    words = text.split()
    if len(words) >= 2:
        # Try 2-word number word first (e.g., "ett par")
        two_word = (words[0] + " " + words[1]).lower()
        if two_word in SWEDISH_NUMBERS:
            value = SWEDISH_NUMBERS[two_word]
            rest = " ".join(words[2:]) if len(words) > 2 else None
            unit = None
            name = rest
            if rest:
                rest_words = rest.split()
                if rest_words and rest_words[0].lower() in SWEDISH_UNITS:
                    unit = rest_words[0]
                    name = " ".join(rest_words[1:])
            return value, None, unit, prefix, name

        # Try 1-word number word
        one_word = words[0].lower()
        if one_word in SWEDISH_NUMBERS:
            value = SWEDISH_NUMBERS[one_word]
            rest = " ".join(words[1:]) if len(words) > 1 else None
            unit = None
            name = rest
            if rest:
                rest_words = rest.split()
                if rest_words and rest_words[0].lower() in SWEDISH_UNITS:
                    unit = rest_words[0]
                    name = " ".join(rest_words[1:])
            return value, None, unit, prefix, name

    # No parseable quantity
    return None, None, None, prefix, text


def _parse_single_quantity(text: str) -> float | None:
    """Parse a single quantity string (for range bounds)."""
    text = text.strip()

    # Mixed number: "3 1/2"
    mixed_match = re.match(r"^(\d+)\s+(\d+)/(\d+)$", text)
    if mixed_match:
        whole = int(mixed_match.group(1))
        num = int(mixed_match.group(2))
        den = int(mixed_match.group(3))
        if den != 0:
            return whole + num / den

    # Fraction: "1/2"
    frac_match = re.match(r"^(\d+)/(\d+)$", text)
    if frac_match:
        num = int(frac_match.group(1))
        den = int(frac_match.group(2))
        if den != 0:
            return num / den

    # Decimal with comma: "0,5"
    comma_match = re.match(r"^([0-9]+,[0-9]+)$", text)
    if comma_match:
        return float(comma_match.group(1).replace(",", "."))

    # Decimal with dot: "1.5"
    dot_match = re.match(r"^([0-9]+\.[0-9]+)$", text)
    if dot_match:
        return float(dot_match.group(1))

    # Whole number: "6"
    whole_match = re.match(r"^(\d+)$", text)
    if whole_match:
        return float(whole_match.group(1))

    return None


def parse_ingredient(text: str) -> ParsedIngredient:
    """Parse a single ingredient text into structured data.

    Args:
        text: Raw ingredient text (e.g., "1/2 dl havregryn", "smör till stekning")

    Returns:
        ParsedIngredient with original_text, name, quantity, unit, prefix, scalable
    """
    text = text.strip()
    if not text:
        return ParsedIngredient(original_text=text, name="", scalable=False)

    # Try to parse quantity and unit from the beginning
    qty_min, qty_max, unit, prefix, name = _parse_quantity(text)

    if qty_min is not None:
        return ParsedIngredient(
            original_text=text,
            name=name or text,  # Fallback to original if name is empty
            quantity_min=qty_min,
            quantity_max=qty_max,
            unit=unit,
            prefix=prefix,
            scalable=True,
        )

    # No parseable quantity - treat entire text as name
    return ParsedIngredient(
        original_text=text,
        name=text,
        quantity_min=None,
        quantity_max=None,
        unit=None,
        prefix=prefix,
        scalable=False,
    )


def parse_ingredients(ingredient_list: list[str]) -> list[ParsedIngredient]:
    """Parse a list of ingredient texts."""
    return [parse_ingredient(text) for text in ingredient_list]


def scale_ingredients(
    ingredients: list[ParsedIngredient],
    original_servings: int | None,
    target_servings: int,
) -> list[ParsedIngredient]:
    """Scale parsed ingredients to target servings.

    Args:
        ingredients: List of parsed ingredients
        original_servings: Original number of servings (None = no scaling)
        target_servings: Target number of servings

    Returns:
        List of scaled ingredients with updated quantities
    """
    if original_servings is None or original_servings <= 0:
        return ingredients

    factor = target_servings / original_servings
    scaled = []

    for ing in ingredients:
        if ing.scalable and ing.quantity_min is not None:
            new_min = ing.quantity_min * factor
            new_max = ing.quantity_max * factor if ing.quantity_max is not None else None

            # Create new ingredient with scaled quantities but preserved original text
            scaled_ing = ParsedIngredient(
                original_text=ing.original_text,
                name=ing.name,
                quantity_min=new_min,
                quantity_max=new_max,
                unit=ing.unit,
                prefix=ing.prefix,
                scalable=True,
            )
            scaled.append(scaled_ing)
        else:
            # Non-scalable ingredient - keep as is
            scaled.append(ing)

    return scaled


def format_quantity(value: float) -> str:
    """Format a quantity value for display.

    - Whole numbers: "6"
    - Simple fractions: "1/2", "3/4" etc.
    - Decimals: "0,5", "1,5" (using comma as decimal separator)
    """
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))

    # Try to express as simple fraction
    common_fractions = {
        0.125: "1/8",
        0.25: "1/4",
        0.3333333333333333: "1/3",
        0.375: "3/8",
        0.5: "1/2",
        0.625: "5/8",
        0.6666666666666666: "2/3",
        0.75: "3/4",
        0.875: "7/8",
    }

    for frac_val, frac_str in common_fractions.items():
        if abs(value - frac_val) < 0.01:
            return frac_str

    # Default: decimal with comma, 1 decimal place
    return f"{value:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def ingredient_to_dict(ing: ParsedIngredient, scaled: ParsedIngredient | None = None) -> dict[str, Any]:
    """Convert ParsedIngredient to dictionary for JSON serialization."""
    result = {
        "original_text": ing.original_text,
        "name": ing.name,
        "quantity_min": ing.quantity_min,
        "quantity_max": ing.quantity_max,
        "unit": ing.unit,
        "prefix": ing.prefix,
        "scalable": ing.scalable,
    }

    if scaled is not None:
        result["scaled_quantity_min"] = scaled.quantity_min
        result["scaled_quantity_max"] = scaled.quantity_max
        result["scaled_quantity_text"] = _format_scaled_quantity(scaled)

    return result


def _format_scaled_quantity(ing: ParsedIngredient) -> str:
    """Format scaled quantity for display."""
    if ing.quantity_min is None:
        return ing.original_text

    prefix = f"{ing.prefix} " if ing.prefix else ""
    unit = f" {ing.unit}" if ing.unit else ""

    if ing.quantity_max is not None and ing.quantity_max != ing.quantity_min:
        min_str = format_quantity(ing.quantity_min)
        max_str = format_quantity(ing.quantity_max)
        return f"{prefix}{min_str}–{max_str}{unit}"
    else:
        qty_str = format_quantity(ing.quantity_min)
        return f"{prefix}{qty_str}{unit}"