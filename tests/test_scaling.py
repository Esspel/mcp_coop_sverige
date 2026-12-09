
from coop_mcp.scaling import parse_quantity, scale_ingredients
from coop_mcp.service import parse_servings
import pytest


def test_parse_whole():
    value, scalable = parse_quantity("6 dl havredryck")
    assert value == 6.0 and scalable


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
    """Test scaling with string-based original servings."""
    result = scale_ingredients(["6 dl havredryck"], "4 portioner", 8)
    assert result[0]["scaled"] == "12 dl havredryck"
    assert result[0]["scalable"] is True


def test_scale_with_stycken_servings():
    """Test scaling with 'stycken' format."""
    result = scale_ingredients(["2 dl mjölk"], "10 stycken", 20)
    assert result[0]["scaled"] == "4 dl mjölk"
    assert result[0]["scalable"] is True


def test_parse_fraction():
    value, scalable = parse_quantity("1/2 tsk salt")
    assert value == 0.5 and scalable


def test_parse_mixed():
    value, scalable = parse_quantity("3 1/2 dl havregryn")
    assert value == 3.5 and scalable


def test_parse_comma_decimal():
    value, scalable = parse_quantity("0,5 dl")
    assert value == 0.5 and scalable


def test_parse_dot_decimal():
    value, scalable = parse_quantity("1.5 kg")
    assert value == 1.5 and scalable


def test_parse_non_numeric():
    value, scalable = parse_quantity("smör eller olja till stekning")
    assert value is None and not scalable


def test_scale_whole_factor():
    result = scale_ingredients(["6 dl havredryck"], 4, 8)
    assert result[0]["original"] == "6 dl havredryck"
    assert result[0]["scaled"] == "12 dl havredryck"
    assert result[0]["scalable"] is True


def test_scale_fraction():
    result = scale_ingredients(["1/2 tsk salt"], 4, 8)
    assert result[0]["scaled"] == "1 tsk salt"
    assert result[0]["scalable"] is True


def test_scale_mixed():
    result = scale_ingredients(["3 1/2 dl havregryn"], 4, 8)
    assert result[0]["scaled"] == "7 dl havregryn"
    assert result[0]["scalable"] is True


def test_scale_non_numeric_unchanged():
    ing = "smör eller olja till stekning"
    result = scale_ingredients([ing], 4, 8)
    assert result[0]["scaled"] == ing
    assert result[0]["scalable"] is False


def test_scale_missing_servings_no_scaling():
    ing = "6 dl havredryck"
    result = scale_ingredients([ing], None, 8)
    assert result[0]["scaled"] == ing
    assert result[0]["scalable"] is False
