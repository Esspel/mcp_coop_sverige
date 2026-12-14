"""Regression tests for the verified 10/13 Dec bug list (second pass)."""

import asyncio

from coop_mcp import __version__, service
from coop_mcp.mcp_server import mcp


def _use(client):
    mcp.coop_client = client


# --- version: handshake must report server version, not fastmcp lib version ---
def test_server_version_is_not_fastmcp_lib_version():
    assert __version__ == "0.1.3"
    assert getattr(mcp, "version", None) == "0.1.3"


# --- _plain keep_raw=False drops duplicated upstream payload ---
def test_plain_keep_raw_false_strips_raw():
    out = service._plain({"items": [1, 2], "raw": {"results": {"items": [1, 2]}}}, keep_raw=False)
    assert out == {"items": [1, 2]}


def test_plain_default_keeps_raw_merge():
    out = service._plain({"name": "x", "raw": {"name": "y", "extra": 1}})
    assert out["extra"] == 1 and out["name"] == "x"


# --- get_store_offers valid_from/to from campaign dates (live-verified keys) ---
def test_normalize_deal_campaign_dates():
    deal = {
        "id": "1452-47032-1136639",
        "campaignStartDate": "2026-12-14T00:00:00",
        "campaignEndDate": "2026-12-20T23:59:59",
        "content": {"title": "Glass"},
        "priceInfo": {"price": 25.0, "isMemberPrice": True},
    }
    out = service._normalize_deal(deal)
    assert out["valid_from"] == "2026-12-14T00:00:00"
    assert out["valid_to"] == "2026-12-20T23:59:59"


# --- get_stores_by_coordinates default limit threaded to client ---
def test_stores_by_coordinates_default_limit():
    seen = {}

    class Client:
        async def get_stores_by_coordinates(self, latitude, longitude, *, limit=None):
            seen["limit"] = limit
            return [{"name": "A"}, {"name": "B"}]

    _use(Client())
    out = asyncio.run(service.get_stores_by_coordinates(59.0, 18.0))
    assert seen["limit"] == 10
    assert len(out["stores"]) == 2


# --- search_entities default online store threaded ---
def test_search_entities_default_store():
    seen = {}

    class Client:
        async def search_entities(self, query, *, store_id=None, take=20, page=0):
            seen["store_id"] = store_id
            return {"items": [], "raw": {"results": {"items": []}}}

    _use(Client())
    out = asyncio.run(service.search_entities("mjölk"))
    assert seen["store_id"] == "253000"
    assert "raw" not in out


# --- search_products passthrough strips raw ---
def test_search_products_strips_raw():
    class Client:
        async def search_products(self, query, *, store_id=None, page=0, take=20, quick_search=False):
            return {"items": [{"id": "1"}], "count": 1, "raw": {"results": {"items": [{"id": "1"}]}}}

    _use(Client())
    out = asyncio.run(service.search_products("mjölk", store_id="253000"))
    assert "raw" not in out
    assert out["items"][0]["id"] == "1"


# --- resolve_store_ledger still works (uses wrapper raw directly, bypasses _plain) ---
def test_resolve_store_ledger_uses_wrapper_raw():
    class Client:
        async def global_search(self, **kw):
            assert kw.get("store") == "253000"
            return {"storesResults": {"results": {"items": [{"name": "Coop Nära Test", "ledgerAccountNumber": "182300", "city": "Teststad"}]}}}

    _use(Client())
    ledger = asyncio.run(service.resolve_store_ledger(store_name="Coop Nära Test"))
    assert ledger == "182300"
