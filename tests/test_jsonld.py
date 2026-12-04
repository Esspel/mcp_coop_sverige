import json

import pytest

from coop_mcp.jsonld_parser import parse_recipe_json_ld


def load_fixture(name: str) -> str:
    with open(f"tests/fixtures/{name}") as f:
        return f.read()


def test_parse_single_recipe():
    recipes = parse_recipe_json_ld(load_fixture("recipe_single.html"))
    assert len(recipes) == 1
    r = recipes[0]
    assert r["name"] == "Havrepannkakor"
    assert r["servings"] == 4
    assert len(r["ingredients"]) == 5
    assert len(r["instructions"]) == 2
    assert r["instructions"][0] == "Blanda ingredienserna."


def test_parse_list_of_recipes():
    recipes = parse_recipe_json_ld(load_fixture("recipe_list.html"))
    assert len(recipes) == 2
    assert [r["name"] for r in recipes] == ["A", "B"]


def test_parse_graph():
    recipes = parse_recipe_json_ld(load_fixture("recipe_graph.html"))
    assert len(recipes) == 2


def test_missing_fields():
    recipes = parse_recipe_json_ld(load_fixture("recipe_list.html"))
    for r in recipes:
        assert r["ingredients"] == []
        assert r["instructions"] == []
        assert r["servings"] is None


def test_security_url_allowlist():
    from coop_mcp.security import is_allowed_coop_url

    assert is_allowed_coop_url("https://external.api.coop.se/x")
    assert not is_allowed_coop_url("https://evil.example.com/x")
    assert not is_allowed_coop_url("ftp://coop.se/x")
