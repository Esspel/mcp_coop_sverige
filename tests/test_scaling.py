"""Scaling tests against the LIVE parser (ingredient_parser).

Previously targeted the dead coop_mcp.scaling duplicate (different contract:
silent no-op on missing servings, ["scaled"] text only). The live contract:
scale_recipe errors when original servings are unknown (never guesses);
quantities are numeric fields + scaled_quantity_text.
"""

import pytest

from coop_mcp.ingredient_parser import ingredient_to_dict, parse_ingredients, scale_ingredients
from coop_mcp.service import parse_servings


def _scaled_as_dicts(texts, original, target):
    scaled = scale_ingredients(parse_ingredients(texts), original, target)
    return [ingredient_to_dict(ing, scaled=ing) for ing in scaled]


def test_parse_servings_int():
    assert parse_servings(4) == 4


def test_parse_servings_float():
    assert parse_servings(4.0) == 4


def test_parse_servings_string_number():
    assert parse_servings("4") == 4


def test_parse_servings_string_with_text():
    assert parse_servings("4 portioner") == 4


def test_parse_servings_stycken():
    assert parse_servings("10 stycken") == 10


def test_parse_servings_ca_format():
    assert parse_servings("Ca 6 portioner") == 6


def test_parse_servings_none_raises():
    with pytest.raises(ValueError, match="missing"):
        parse_servings(None)


def test_parse_servings_empty_string_raises():
    with pytest.raises(ValueError, match="empty"):
        parse_servings("")


def test_parse_servings_unknown_text_raises():
    with pytest.raises(ValueError, match="Could not parse"):
        parse_servings("okänt")


def test_parse_servings_zero_raises():
    with pytest.raises(ValueError, match="positive"):
        parse_servings(0)


def test_parse_servings_negative_raises():
    with pytest.raises(ValueError, match="positive"):
        parse_servings(-2)


def test_scale_with_string_servings():
    """String original servings parse via parse_servings before scaling."""
    result = _scaled_as_dicts(["6 dl havredryck"], parse_servings("4 portioner"), 8)
    assert result[0]["quantity_min"] == 12.0
    assert result[0]["unit"] == "dl"
    assert result[0]["scaled_quantity_text"] == "12 dl"


def test_scale_with_stycken_servings():
    result = _scaled_as_dicts(["2 dl mjölk"], parse_servings("10 stycken"), 20)
    assert result[0]["quantity_min"] == 4.0
    assert result[0]["scaled_quantity_text"] == "4 dl"


def test_scale_fraction():
    result = _scaled_as_dicts(["1/2 tsk salt"], 4, 8)
    assert result[0]["quantity_min"] == 1.0 and result[0]["scalable"] is True


def test_scale_mixed():
    result = _scaled_as_dicts(["3 1/2 dl havregryn"], 4, 8)
    assert result[0]["quantity_min"] == 7.0


def test_scale_non_numeric_unchanged():
    ing = "smör eller olja till stekning"
    result = _scaled_as_dicts([ing], 4, 8)
    assert result[0]["quantity_min"] is None and result[0]["scalable"] is False
    assert result[0]["name"] == ing


def test_scale_missing_servings_never_guesses():
    # Live parser guard: unknown original servings pass through unchanged;
    # the service layer rejects instead of scaling (see test_real_api_shapes).
    ing = parse_ingredients(["6 dl havredryck"])[0]
    assert scale_ingredients([ing], None, 8)[0].quantity_min == 6.0


def test_parse_comma_decimal():
    ing = parse_ingredients(["0,5 dl mjölk"])[0]
    assert ing.quantity_min == 0.5 and ing.scalable
