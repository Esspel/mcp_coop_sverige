import pytest

from coop_mcp.ingredient_parser import (
    parse_ingredient,
    parse_ingredients,
    scale_ingredients,
    ParsedIngredient,
    format_quantity,
)


def test_parse_whole_number():
    """Test parsing whole number quantities."""
    result = parse_ingredient("6 dl havredryck")
    assert result.original_text == "6 dl havredryck"
    assert result.quantity_min == 6.0
    assert result.quantity_max is None
    assert result.unit == "dl"
    assert result.name == "havredryck"
    assert result.scalable is True


def test_parse_fraction():
    """Test parsing fraction quantities."""
    result = parse_ingredient("1/2 tsk salt")
    assert result.quantity_min == 0.5
    assert result.unit == "tsk"
    assert result.name == "salt"
    assert result.scalable is True


def test_parse_mixed_number():
    """Test parsing mixed numbers (e.g., 3 1/2)."""
    result = parse_ingredient("3 1/2 dl havregryn")
    assert result.quantity_min == 3.5
    assert result.unit == "dl"
    assert result.name == "havregryn"
    assert result.scalable is True


def test_parse_comma_decimal():
    """Test parsing decimal with comma (Swedish format)."""
    result = parse_ingredient("0,5 dl olja")
    assert result.quantity_min == 0.5
    assert result.unit == "dl"
    assert result.name == "olja"
    assert result.scalable is True


def test_parse_dot_decimal():
    """Test parsing decimal with dot."""
    result = parse_ingredient("1.5 kg kött")
    assert result.quantity_min == 1.5
    assert result.unit == "kg"
    assert result.name == "kött"
    assert result.scalable is True


def test_parse_range_dash():
    """Test parsing range with dash (1-2)."""
    result = parse_ingredient("1-2 msk honung")
    assert result.quantity_min == 1.0
    assert result.quantity_max == 2.0
    assert result.unit == "msk"
    assert result.name == "honung"
    assert result.scalable is True


def test_parse_range_en_dash():
    """Test parsing range with en dash (1–2)."""
    result = parse_ingredient("1–2 msk honung")
    assert result.quantity_min == 1.0
    assert result.quantity_max == 2.0
    assert result.unit == "msk"
    assert result.name == "honung"
    assert result.scalable is True


def test_parse_range_till():
    """Test parsing range with 'till' (1 till 2)."""
    result = parse_ingredient("1 till 2 msk honung")
    assert result.quantity_min == 1.0
    assert result.quantity_max == 2.0
    assert result.unit == "msk"
    assert result.name == "honung"
    assert result.scalable is True


def test_parse_prefix_ca():
    """Test parsing 'ca' prefix."""
    result = parse_ingredient("ca 200 g smör")
    assert result.quantity_min == 200.0
    assert result.prefix == "ca"
    assert result.unit == "g"
    assert result.name == "smör"
    assert result.scalable is True


def test_parse_prefix_cirka():
    """Test parsing 'cirka' prefix."""
    result = parse_ingredient("cirka 300 g mjöl")
    assert result.quantity_min == 300.0
    assert result.prefix == "cirka"
    assert result.unit == "g"
    assert result.name == "mjöl"
    assert result.scalable is True


def test_parse_non_numeric():
    """Test non-numeric quantities."""
    result = parse_ingredient("smör eller olja till stekning")
    assert result.quantity_min is None
    assert result.quantity_max is None
    assert result.scalable is False
    assert result.name == "smör eller olja till stekning"


def test_parse_swedish_number_words():
    """Test parsing Swedish number words."""
    result = parse_ingredient("en dl vatten")
    assert result.quantity_min == 1.0
    assert result.unit == "dl"
    assert result.name == "vatten"
    assert result.scalable is True

    result = parse_ingredient("två msk socker")
    assert result.quantity_min == 2.0
    assert result.unit == "msk"
    assert result.name == "socker"
    assert result.scalable is True

    result = parse_ingredient("ett par ägg")
    assert result.quantity_min == 2.0
    assert result.unit is None
    assert result.name == "ägg"
    assert result.scalable is True


def test_parse_2_st():
    """Test parsing '2 st'."""
    result = parse_ingredient("2 st ägg")
    assert result.quantity_min == 2.0
    assert result.unit == "st"
    assert result.name == "ägg"
    assert result.scalable is True


def test_scale_ingredients():
    """Test scaling parsed ingredients."""
    ingredients = [
        ParsedIngredient(
            original_text="6 dl havredryck",
            name="havredryck",
            quantity_min=6.0,
            unit="dl",
            scalable=True,
        ),
        ParsedIngredient(
            original_text="1/2 tsk salt",
            name="salt",
            quantity_min=0.5,
            unit="tsk",
            scalable=True,
        ),
        ParsedIngredient(
            original_text="smör till stekning",
            name="smör till stekning",
            scalable=False,
        ),
    ]

    scaled = scale_ingredients(ingredients, 4, 8)

    assert scaled[0].quantity_min == 12.0
    assert scaled[0].scalable is True

    assert scaled[1].quantity_min == 1.0
    assert scaled[1].scalable is True

    # Non-scalable unchanged
    assert scaled[2].quantity_min is None
    assert scaled[2].scalable is False


def test_scale_range():
    """Test scaling range quantities."""
    ingredients = [
        ParsedIngredient(
            original_text="1-2 msk honung",
            name="honung",
            quantity_min=1.0,
            quantity_max=2.0,
            unit="msk",
            scalable=True,
        ),
    ]

    scaled = scale_ingredients(ingredients, 4, 6)

    assert scaled[0].quantity_min == 1.5
    assert scaled[0].quantity_max == 3.0
    assert scaled[0].scalable is True


def test_format_quantity():
    """Test quantity formatting for display."""
    assert format_quantity(6.0) == "6"
    assert format_quantity(0.5) == "1/2"
    assert format_quantity(0.25) == "1/4"
    assert format_quantity(0.75) == "3/4"
    assert format_quantity(1.5) == "1,5"
    assert format_quantity(3.5) == "3,5"
    assert format_quantity(0.333333333) == "1/3"
    assert format_quantity(0.666666666) == "2/3"


def test_parse_ingredients_list():
    """Test parsing a list of ingredients."""
    raw = [
        "6 dl havredryck",
        "3 1/2 dl havregryn",
        "4 ägg",
        "1/2 tsk salt",
        "smör eller olja till stekning",
    ]

    parsed = parse_ingredients(raw)

    assert len(parsed) == 5
    assert parsed[0].quantity_min == 6.0
    assert parsed[1].quantity_min == 3.5
    assert parsed[2].quantity_min == 4.0
    assert parsed[3].quantity_min == 0.5
    assert parsed[4].scalable is False


def test_no_servings_no_scaling():
    """Test that missing servings results in no scaling."""
    ingredients = [
        ParsedIngredient(
            original_text="6 dl havredryck",
            name="havredryck",
            quantity_min=6.0,
            unit="dl",
            scalable=True,
        ),
    ]

    scaled = scale_ingredients(ingredients, None, 8)
    assert scaled[0].quantity_min == 6.0

    scaled = scale_ingredients(ingredients, 0, 8)
    assert scaled[0].quantity_min == 6.0