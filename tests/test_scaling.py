import pytest

from coop_mcp.scaling import parse_quantity, scale_ingredients


def test_parse_whole():
    value, scalable = parse_quantity("6 dl havredryck")
    assert value == 6.0 and scalable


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
