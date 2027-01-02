"""Regression tests for the audit remediation.

All fakes mimic the *installed* coop_api shapes (model_dump()/raw), not
invented dicts — see tests/test_real_api_shapes.py for the same principle.
These tests were written before the fixes (red) and must stay green.
"""

from __future__ import annotations

import secrets

import pytest
from coop_api.exceptions import CoopAPIError
from coop_api.models.offers import PersonalOffer
from coop_api.models.purchase_history import PurchaseHistoryEntry
from coop_api.models.shopping_list import ShoppingListItem

from coop_mcp import service
from coop_mcp.coop_api import CoopAsyncClient


def _detail(rid=111, ext=8899769, name="Soppa", servings=4, rating=4.5, votes=6, parts=None):
    d = {
        "id": 16860,
        "externalId": ext,
        "name": name,
        "numberOfServings": None,
        "yieldValue": float(servings),
        "avgRating": rating,
        "numberOfVotes": votes,
        "cookingTime": "30 minuter",
        "prepTime": "10 minuter",
        "totalTime": "40 minuter",
        "recipePart": parts or [{"name": "", "ingredients": [{"name": "Mjölk", "quantity": 2, "unit": "dl"}]}],
    }
    return d


@pytest.fixture()
def fake_client(monkeypatch):
    class Fake:
        def __init__(self):
            self.calls = []
            self.details = {}
            self.lists = []
            self.updated = None
            self.offers = []
            self.purchase_raw = []
            self.search_payload = {"results": {"count": 150, "items": [], "facets": []}}

        async def get_recipe_by_id(self, rid):
            self.calls.append(("get_recipe_by_id", rid))
            if rid in self.details:
                return self.details[rid]
            raise CoopAPIError(f"not found {rid}")

        async def search_recipes(self, **kw):
            self.calls.append(("search", kw))
            return self.search_payload

        async def get_shopping_lists(self):
            return self.lists

        async def update_item_in_shopping_list(self, **kw):
            self.updated = kw
            return {}

        async def add_item_to_shopping_list(self, **kw):
            self.calls.append(("add", kw))
            return {}

        async def get_personal_offers(self, store_ledger=None):
            self.calls.append(("offers", store_ledger))
            return self.offers

        async def add_offer_to_shopping_list(self, list_id, offer):
            # Mimic upstream: needs .offer_data / .identifier
            assert hasattr(offer, "offer_data"), f"offer must be PersonalOffer, got {type(offer)}"
            self.calls.append(("add_offer", list_id, offer.identifier))
            return {}

        async def get_purchase_history(self, year=None, month=None):
            return self.purchase_raw

        async def get_loyalty_summary_yearly(self, *a, **kw):
            return {"monetaryEarnings": 12.0, "pointGroupings": []}

        async def get_loyalty_timeline(self):
            return {"bonusProgressPoints": "10/100", "bonusProgressMonetary": "x", "levels": [{"id": 1, "label": "Nivå 1", "current": True}]}

    fake = Fake()
    monkeypatch.setattr(service, "get_client", lambda: fake)
    return fake


# ---------------------------------------------------------------- shopping
def test_shopping_item_preserves_placement_and_checked(fake_client):
    item = ShoppingListItem.from_dict({"Placement": "Grönsaker", "Checked": True, "Name": "Mjölk", "Quantity": "2", "Unit": "st", "ProductId": "p1"})
    out = service._normalize_shopping_list_item(item.model_dump())
    assert out["sorting_group"] == "Grönsaker"
    assert out["is_checked"] is True


@pytest.mark.asyncio
async def test_add_item_empty_upstream_result_is_success_not_nulls(fake_client):
    out = await service.add_shopping_list_item("L1", "Mjölk")
    assert out.get("success") is True
    assert out.get("name") in (None, "Mjölk") or "name" not in out


@pytest.mark.asyncio
async def test_toggle_flips_latest_fetched_value(fake_client):
    fake_client.lists = [{"id": "L1", "name": "x", "items": [{"id": "p1", "name": "Mjölk", "checked": False}]}]
    # simulate concurrent Coop-app change: list state as fetched at call time
    fake_client.lists[0]["items"][0]["checked"] = True
    await service.toggle_shopping_list_item("L1", "p1")
    assert fake_client.updated["is_checked"] is False  # flipped latest (True->False)


@pytest.mark.asyncio
async def test_toggle_explicit_sets_without_fetch(fake_client):
    fake_client.lists = [{"id": "L1", "items": [{"id": "p1", "checked": True}]}]
    await service.toggle_shopping_list_item("L1", "p1", is_checked=True)
    assert fake_client.updated["is_checked"] is True


@pytest.mark.asyncio
async def test_toggle_missing_item_errors(fake_client):
    fake_client.lists = [{"id": "L1", "items": []}]
    with pytest.raises(CoopAPIError):
        await service.toggle_shopping_list_item("L1", "nope")


# -------------------------------------------------------------------- offers
@pytest.mark.asyncio
async def test_personal_offers_forwards_store_ledger(fake_client):
    fake_client.offers = [{"identifier": "o1", "title": "T"}]
    out = await service.get_personal_offers(store_ledger="123456")
    assert ("offers", "123456") in fake_client.calls
    assert out["offers"]


def test_offer_dict_converted_to_personal_offer_object(fake_client):
    # Wrapper layer: dict must become PersonalOffer before upstream call.
    import asyncio

    class Up:
        def __init__(self):
            self.seen = None

        async def add_offer_to_shopping_list(self, lid, offer):
            self.seen = offer
            return {}

    wrapper = CoopAsyncClient.__new__(CoopAsyncClient)
    up = Up()

    async def _ensure():
        return up

    wrapper._ensure_client = _ensure  # type: ignore[method-assign]
    asyncio.run(wrapper.add_offer_to_shopping_list("L1", {"identifier": "o9", "title": "T", "offerData": {"a": 1}}))
    assert isinstance(up.seen, PersonalOffer)
    assert up.seen.identifier == "o9"


# ------------------------------------------------------------------ purchase
@pytest.mark.asyncio
async def test_purchase_history_accepts_wrapper_list_shape(fake_client):
    entry = PurchaseHistoryEntry.from_dict({"storeLedgerAccountNumber": "253000", "date": "2026-01-01", "pointsEarned": 10, "bonusEarned": 1.5, "totalAmount": 99.0, "totalAmount2": 0})
    fake_client.purchase_raw = [entry.raw]
    out = await service.get_purchase_history(2026, 1)
    assert out["purchases"], "wrapper list[raw] must not normalize to []"
    assert out["purchases"][0]["store_ledger"] == "253000"
    assert out["purchases"][0]["points_earned"] == 10


# ------------------------------------------------------------------- loyalty
@pytest.mark.asyncio
async def test_loyalty_summary_no_year_param(fake_client):
    out = await service.get_loyalty_summary()
    assert "requested_year" not in out


# -------------------------------------------------------------------- detail
@pytest.mark.asyncio
async def test_fetch_detail_rejects_both_id_and_url(fake_client):
    fake_client.details[111] = _detail()
    with pytest.raises((ValueError, CoopAPIError)):
        await service.get_recipe(recipe_id=111, url="https://www.coop.se/recept/111-x")


@pytest.mark.asyncio
async def test_scale_returns_grouped_and_flat(fake_client):
    fake_client.details[8899769] = _detail(
        parts=[
            {"name": "Sås", "ingredients": [{"name": "Grädde", "quantity": 2, "unit": "dl"}]},
            {"name": "Bas", "ingredients": [{"name": "Potatis", "quantity": 4, "unit": "st"}]},
        ]
    )
    out = await service.scale_recipe(recipe_id=8899769, servings=8)
    assert out["scaled_ingredients"]
    groups = out["scaled_ingredient_groups"]
    assert [g["name"] for g in groups] == ["Sås", "Bas"]
    assert groups[0]["ingredients"][0]["name"] == "Grädde"


# ------------------------------------------------------------------- compare
@pytest.mark.asyncio
async def test_compare_rejects_mixed_ids_and_urls(fake_client):
    with pytest.raises((ValueError, CoopAPIError)):
        await service.compare_recipes(recipe_ids=[1, 2], urls=["https://www.coop.se/recept/3-x", "https://www.coop.se/recept/4-y"])


@pytest.mark.asyncio
async def test_compare_rejects_more_than_five_and_dedupes(fake_client):
    fake_client.details[1] = _detail(rid=1, ext=1, name="A")
    with pytest.raises((ValueError, CoopAPIError)):
        await service.compare_recipes(recipe_ids=[1, 1, 2, 3, 4, 5, 6])


@pytest.mark.asyncio
async def test_compare_same_name_differences_both_present(fake_client):
    fake_client.details[1] = _detail(rid=1, ext=1, name="Samma", servings=4)
    fake_client.details[2] = _detail(rid=2, ext=2, name="Samma", servings=2)
    out = await service.compare_recipes(recipe_ids=[1, 2])
    diff = out["comparison"]["differences"].get("servings", {})
    assert len(diff) == 2
    assert "nutrition" in out["recipes"][0]
    assert "categories" in out["recipes"][0]
    assert "url" in out["recipes"][0]


@pytest.mark.asyncio
async def test_compare_one_success_is_error(fake_client):
    fake_client.details[1] = _detail(rid=1, ext=1)
    with pytest.raises((ValueError, CoopAPIError)):
        await service.compare_recipes(recipe_ids=[1, 2, 3])


# -------------------------------------------------------------------- search
def _wrapper_with_payload(payload):
    class Up:
        async def search_recipes(self, query="", categories=None):
            class R:
                raw = payload

            return R()

    w = CoopAsyncClient.__new__(CoopAsyncClient)

    async def _ensure():
        return Up()

    w._ensure_client = _ensure  # type: ignore[method-assign]
    return w


@pytest.mark.asyncio
async def test_search_unknown_sort_by_errors(fake_client):
    w = _wrapper_with_payload({"results": {"count": 1, "items": [{"id": 1, "name": "X"}], "facets": []}})
    with pytest.raises(ValueError):
        await w.search_recipes(sort_by="bogus")


@pytest.mark.asyncio
async def test_search_count_fields_split():
    items = [{"id": i, "name": f"R{i}", "categories": ["Middag"], "ingredients": [{"name": "Mjölk"}] if i < 4 else []} for i in range(16)]
    w = _wrapper_with_payload({"results": {"count": 150, "items": items, "facets": []}})
    raw = await w.search_recipes(ingredients=["Mjölk"])
    out = service._normalize_search_response(raw)
    assert out["upstream_total"] == 150
    assert out["returned_count"] == 16
    assert out["filtered_count"] == 4
    assert out["count_is_partial"] is True
    assert out["total"] == 150  # legacy alias
    assert out["returned"] == len(out["recipes"])


@pytest.mark.asyncio
async def test_search_no_filter_counts():
    items = [{"id": i, "name": f"R{i}"} for i in range(16)]
    w = _wrapper_with_payload({"results": {"count": 150, "items": items, "facets": []}})
    raw = await w.search_recipes()
    out = service._normalize_search_response(raw)
    assert out["filtered_count"] == 16
    # fake upstream ignores skip/take and always returns the same 16 of 150:
    # retrieval is genuinely incomplete, so partial must be reported honestly
    assert out["count_is_partial"] is True
    assert out["categories"] is not None


# --------------------------------------------------------------------- auth
def _client_with_env(monkeypatch, **env):
    from fastmcp.client import Client as _C  # noqa: F401  (ensure fastmcp importable)
    from starlette.testclient import TestClient

    for k, v in env.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    import importlib

    import coop_mcp.main as main_mod

    importlib.reload(main_mod)
    return TestClient(main_mod.build_app(), raise_server_exceptions=False)


def test_auth_requires_key_always(monkeypatch):
    # Auth is always on now (per-user keys); no "disabled" mode anymore.
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    assert c.get("/healthz").status_code == 200
    r = c.post("/mcp", json={}, headers={"Accept": "application/json, text/event-stream"})
    assert r.status_code == 401


def test_auth_rejects_missing_and_wrong_key(monkeypatch):
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    assert c.post("/mcp", json={}, headers={"Accept": "application/json"}).status_code == 401
    assert c.post("/mcp", json={}, headers={"MCP-API-Key": "fel", "Accept": "application/json"}).status_code == 401
    assert c.get("/healthz").status_code == 200


def test_auth_custom_path_protects_new_path_not_old(monkeypatch):
    c = _client_with_env(monkeypatch, MCP_API_PATH="/custom-mcp")
    assert c.post("/custom-mcp", json={}, headers={"Accept": "application/json"}).status_code == 401
    assert c.post("/mcp", json={}, headers={"Accept": "application/json"}).status_code == 404
    assert c.get("/healthz").status_code == 200


def test_auth_correct_key_passes_middleware(monkeypatch):
    # In the new per-user model there is no shared key; a valid key comes from
    # the user database. With no users registered, "sekret" is rejected.
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.post("/mcp", json={}, headers={"MCP-API-Key": "sekret", "Accept": "application/json, text/event-stream", "Content-Type": "application/json"})
    assert r.status_code == 401


def test_oauth_protected_resource_discovery(monkeypatch):
    """RFC 9728 protected-resource discovery advertises the built-in auth server."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.get("/.well-known/oauth-protected-resource")
    assert r.status_code == 200
    data = r.json()
    assert data["authorization_servers"] == ["http://testserver"]
    assert data["resource"] == "http://testserver/mcp"


def test_revoke_key_page_and_flow(monkeypatch):
    """GET /revoke-key shows form; revoke_user_api_key invalidates the key."""
    from coop_mcp.auth import create_user, find_user_by_api_key, revoke_user_api_key

    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")

    # Create a user directly in the DB.
    user_id, api_key = create_user(f"revoketest_{secrets.token_hex(4)}", "")

    # GET the revocation form.
    r = c.get("/revoke-key")
    assert r.status_code == 200
    assert "Återkalla MCP-API-nyckel" in r.text

    # Key is valid before revocation.
    assert find_user_by_api_key(api_key) is not None

    # Revoke it.
    assert revoke_user_api_key(user_id) is True
    assert find_user_by_api_key(api_key) is None  # key no longer authenticates

    # Revoking again returns False (already revoked).
    assert revoke_user_api_key(user_id) is False


async def test_no_deactivate_tool_and_loyalty_renamed():
    from coop_mcp.mcp_server import mcp

    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    assert "deactivate_offer" not in names
    assert "get_loyalty_bonus_levels" in names
    assert "get_loyalty_timeline" not in names
