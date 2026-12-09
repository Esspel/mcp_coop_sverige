"""Regression tests using the real captured Coop payloads (test_detail.json / test_output.json)."""

import asyncio
import json
from pathlib import Path

import pytest
from coop_api.exceptions import CoopAPIError

from coop_mcp import service
from coop_mcp.coop_api import CoopAsyncClient
from coop_mcp.mcp_server import mcp

ROOT = Path(__file__).resolve().parents[1]
DETAIL = json.loads((ROOT / "test_detail.json").read_text(encoding="utf-8"))
SEARCH = json.loads((ROOT / "test_output.json").read_text(encoding="utf-8"))


class DictClient:
    """Duck-typed wrapper stand-in returning plain dicts (post-wrapper shape)."""

    def __init__(self, detail=None, fail_ids=()):
        self.detail = detail or {}
        self.fail_ids = set(fail_ids)
        self.requested = []

    async def get_recipe_by_id(self, recipe_id):
        self.requested.append(recipe_id)
        if recipe_id in self.fail_ids or str(recipe_id) in self.fail_ids:
            raise CoopAPIError("API error 400: not valid")
        return dict(self.detail)

    async def get_loyalty_balance(self):
        return {"points": 0, "monetaryEarnings": 0.0}

    async def get_loyalty_summary_yearly(self, year=None):
        return {"monetaryEarnings": 12.5, "pointGroupings": [{"id": 1, "label": "x", "points": 0, "monetary": 0.0}]}

    async def get_loyalty_timeline(self):
        return {"bonusProgressPoints": "0", "levels": [{"id": 1, "label": "a", "current": False, "amountRequired": 0, "amountRemaining": 0, "percentage": 0.0, "monetaryEarnings": 0.0}]}


def _use(client):
    mcp.coop_client = client


# --- 1. servings: numberOfServings is null, yieldValue=4.0 (real detail) ---
def test_scale_real_detail_uses_yield_value():
    _use(DictClient(DETAIL))
    out = asyncio.run(service.scale_recipe(recipe_id=8899769, servings=2))
    assert out["original_servings"] == 4
    assert out["recipe_id"] == 8899769  # externalId, not internal id 16860
    first = out["scaled_ingredients"][0]
    assert first["name"] == "havredryck"
    assert first["quantity_min"] == 3.0  # 6.0 * 2/4


def test_scale_missing_servings_errors_clearly():
    _use(DictClient({"id": 1, "numberOfServings": None, "yieldValue": None, "ingredients": []}))
    with pytest.raises(ValueError, match="original servings"):
        asyncio.run(service.scale_recipe(recipe_id=1, servings=2))


def test_normalize_detail_real_shape():
    norm = service._normalize_detail_response(DETAIL)
    assert norm["servings"] == 4.0
    assert norm["external_id"] == 8899769
    assert norm["recipe_id"] == 8899769
    assert len(norm["ingredients"]) == 6
    assert norm["rating"] == pytest.approx(4.1667, abs=1e-3)


# --- 2. compare: individual fetch, partial failure kept ---
def test_compare_partial_failure_kept():
    client = DictClient(DETAIL, fail_ids={8708105})
    _use(client)
    out = asyncio.run(service.compare_recipes(recipe_ids=[8899769, 8708105]))
    assert out["count"] == 1
    assert out["recipes"][0]["name"] == "Havrepannkakor"
    assert out["errors"][0]["recipe_id"] == 8708105
    assert client.requested == [8899769, 8708105]  # never comma-joined


def test_compare_rejects_comma_id():
    _use(DictClient(DETAIL))
    with pytest.raises(ValueError, match="Invalid recipe id"):
        asyncio.run(service.compare_recipes(recipe_ids=["8474877,8708105", "8708105"]))


# --- 4. facets: real recursive {item, categories} shape ---
def test_extract_categories_real_search_payload():
    cats = CoopAsyncClient.extract_categories(SEARCH)
    assert "Pannkakor" in cats and "Plättar" in cats and "Typ av rätt" in cats
    assert len(cats) == len(set(cats))  # deduped


def test_facet_names_legacy_shape_still_works():
    data = {"results": {"facets": [{"name": "category", "values": [{"name": "Middag"}]}]}}
    assert CoopAsyncClient.extract_categories(data) == ["Middag"]


# --- 5. loyalty: zero preserved, empty raises ---
def test_loyalty_zero_points_preserved():
    _use(DictClient())
    out = asyncio.run(service.get_loyalty_balance())
    assert out["total_points"] == 0 and out["available_points"] == 0


def test_loyalty_empty_raises_not_nulls():
    class Empty:
        async def get_loyalty_balance(self):
            return {}

    _use(Empty())
    with pytest.raises(CoopAPIError):
        asyncio.run(service.get_loyalty_balance())


def test_loyalty_summary_year_annotated_and_timeline_limit():
    _use(DictClient())
    s = asyncio.run(service.get_loyalty_summary(year=2024))
    assert s["requested_year"] == 2024 and s["monetary_earnings"] == 12.5
    t = asyncio.run(service.get_loyalty_timeline(limit=0))
    assert t["levels"] == []
    with pytest.raises(ValueError):
        asyncio.run(service.get_loyalty_summary(year=1999))


# --- 3/6/7. stores ---
def test_store_info_empty_raises():
    with pytest.raises(CoopAPIError, match="Store not found"):
        service._normalize_store_info({})


def test_store_zero_lat_preserved():
    out = service._normalize_store({"id": "1", "name": "S", "latitude": 0.0, "distanceKm": 0.0})
    assert out["latitude"] == 0.0 and out["distance_km"] == 0.0


def test_wrapper_rejects_non_six_digit_ledger():
    client = CoopAsyncClient()
    with pytest.raises(CoopAPIError, match="six digits"):
        asyncio.run(client.get_store_info("517"))
    with pytest.raises(CoopAPIError, match="six digits"):
        asyncio.run(client.get_sorting_groups("517"))


def test_normalize_search_preserves_zero_rating():
    data = {"results": {"count": 1, "items": [{"id": "1", "name": "A", "average_rating": 0, "yield_value": 4}], "facets": []}}
    out = service._normalize_search_response(data)
    assert out["recipes"][0]["rating"] == 0


# --- security-review regressions ---
def test_safe_coop_url_blocks_foreign_and_scheme_payloads():
    from coop_mcp.security import safe_coop_url

    assert safe_coop_url("https://evil.example/x", 42).endswith("/recept/42")
    assert safe_coop_url("javascript:alert(1)", 42).endswith("/recept/42")
    assert safe_coop_url("/recept/pannkakor/", 42) == "https://www.coop.se/recept/pannkakor/"
    assert safe_coop_url("https://www.coop.se/recept/x/", 42) == "https://www.coop.se/recept/x/"
    assert safe_coop_url("//evil.example/x", 42).endswith("/recept/42")


def test_invalid_recipe_id_rejected_before_upstream():
    client = DictClient(DETAIL)
    _use(client)
    with pytest.raises(ValueError):
        asyncio.run(service.scale_recipe(recipe_id="1" + chr(10) + "FAKE LOG", servings=2))
    assert client.requested == []


def test_loyalty_balance_has_no_member_number():
    _use(DictClient())
    out = asyncio.run(service.get_loyalty_balance())
    assert "member_number" not in out


# --- security-review round 2 regressions ---
def test_url_allowlist_against_parser_differentials():
    from coop_mcp.security import is_allowed_coop_url

    # userinfo trick: real host is evil.example
    assert not is_allowed_coop_url("https://www.coop.se@evil.example/x")
    # suffix trick
    assert not is_allowed_coop_url("https://www.coop.se.evil.example/x")
    # credentials / port smuggling
    assert not is_allowed_coop_url("https://user:pass@www.coop.se/x")
    assert not is_allowed_coop_url("https://www.coop.se:8443/x")
    # whitespace/control/backslash differentials
    assert not is_allowed_coop_url(r"https://www.coop.se\@evil.example/x")
    assert not is_allowed_coop_url("https://www.coop.se%09@evil.example/x".replace("%09", chr(9)))
    assert not is_allowed_coop_url("https://www.coop.se/x" + chr(10))
    assert not is_allowed_coop_url(" https://www.coop.se/x")
    # trailing dot is normalized; exact hosts pass
    assert is_allowed_coop_url("https://www.coop.se./recept/x/")
    assert is_allowed_coop_url("https://external.api.coop.se/x")


def test_fallback_id_cannot_inject_url_structure():
    from coop_mcp.security import safe_coop_url

    out = safe_coop_url("https://evil.example/x", "../../admin?x=1#frag")
    assert out == "https://www.coop.se/recept/..%2F..%2Fadmin%3Fx%3D1%23frag"
    assert "/admin" not in out.split("/recept/")[1].replace("%2F", "")


def test_safe_coop_url_rejects_dot_segments_and_rebuilds():
    from coop_mcp.security import safe_coop_url

    assert safe_coop_url("/recept/../secret", 7).endswith("/recept/7")
    assert safe_coop_url("https://WWW.COOP.SE/recept/x/?a=1", 7) == "https://www.coop.se/recept/x/?a=1"


def test_log_safe_strips_all_control_chars():
    bad = "ok" + chr(27) + "[31mred" + chr(0x85) + "next" + chr(0x202e) + "line" + chr(10) + "forged"
    out = service._log_safe(bad)
    assert chr(27) not in out and chr(0x85) not in out and chr(0x202e) not in out and chr(10) not in out
    assert "[31mred" in out and "forged" in out
    assert len(service._log_safe("x" * 500)) <= 200
