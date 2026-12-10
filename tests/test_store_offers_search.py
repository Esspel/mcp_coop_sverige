"""Store offers, global search, and store-name resolution (mocked upstream).

Fixtures mirror the real wire shapes verified live (2026-12-10) against
``coop-api``: global-search sections are ``{results: {count, items}}`` (top
``results`` section is flat), store items carry ``ledgerAccountNumber`` as an
int, product prices live in ``salesPriceData.b2cPrice``, and sorting-groups
payloads are groups -> campaigns -> products (``content``/``priceInformation``
per ``coop_api.models.offers.Deal``).
"""

import pytest
from coop_api.exceptions import CoopAPIError

from coop_mcp import service
from coop_mcp.mcp_server import mcp

TORS = {"name": "Coop Östra Torget Torshälla", "ledgerAccountNumber": 182300, "city": "Torshälla", "address": "Östra Torget 1", "zip": "63507", "url": "/butiker-erbjudanden/coop/coop-ostra-torget-torshalla/"}
JONK = {"name": "Coop Östra Torget", "ledgerAccountNumber": 75900, "city": "Jönköping", "address": "Östra Torget 2", "zip": "55418", "url": "/butiker-erbjudanden/coop/coop-ostra-torget/"}
ESK = {"name": "Coop Eskilstunavägen Torshälla", "ledgerAccountNumber": 186130, "city": "Torshälla", "address": "Eskilstunavägen 3", "zip": "63508", "url": "/butiker-erbjudanden/coop/coop-eskilstunavagen-torshalla/"}

SORTING_PAYLOAD = [
    {
        "id": "g1",
        "name": "Kött & fågel",
        "campaigns": [
            {
                "id": "camp-1",
                "campaignId": "camp-1",
                "heading": "Kycklingfilé",
                "content": {"title": "Kycklingfilé", "brand": "Coop", "description": "Svensk kyckling", "externalId": "7300156000001"},
                "priceInformation": {"unifiedSplash": {"value": "49:95", "unit": "kr/kg", "tag": ""}, "isMemberPrice": True, "comparativePriceText": "kr/kg", "validFrom": "2026-12-07", "validTo": "2026-12-13"},
                "clusterInteriorOffers": [{"externalId": "7300156000001", "campaignId": "camp-1", "content": {"title": "Kycklingfilé 900g", "brand": "Coop", "weightVolume": "900 g"}}],
            },
            {
                "id": "camp-2",
                "heading": "Nötfärs",
                "content": {"title": "Nötfärs", "brand": "Coop", "description": "10% fett", "externalId": "7300156000002"},
                "priceInformation": {"price": "79,95", "comparativePriceText": "kr/kg", "validFrom": "2026-12-07", "validTo": "2026-12-13"},
            },
        ],
    }
]

GLOBAL_RAW = {
    "queryUsed": "pannkakor",
    "results": {
        "count": 21,
        "items": [
            {
                "id": "111",
                "type": "Product",
                "ean": "111",
                "name": "Pannkakor 16-pack",
                "manufacturerName": "Kungsörnen",
                "salesPriceData": {"b2cPrice": 52.01},
                "comparativePriceText": "kr/kg",
                "url": "/produkt/pannkakor/",
            }
        ],
    },
    "storesResults": {"results": {"count": 1, "items": [dict(TORS, ledgerAccountNumber=182300)]}},
    "editorialContentResults": {
        "results": {"count": 1, "items": [{"id": "e1", "type": "EditorialContentEntity", "name": "Vår kokbok", "headline": "Vår kokbok", "preamble": "Intro", "published": "2016-05-03", "url": "/recept/Var-kokbok/"}]}
    },
    "pointshopResults": {
        "results": {"count": 1, "items": [{"id": "p1", "type": "PointshopEntity", "name": "Pannkakor", "headline": "Pannkakor", "preamble": "300 g", "pointPrice": 2000, "url": "/redirect/pointshop/p1"}]}
    },
    "recipesResults": {
        "results": {
            "count": 150,
            "items": [
                {
                    "id": "8899769",
                    "type": "RecipesEntity",
                    "name": "Havrepannkakor",
                    "cooking_time": "30 min",
                    "yield_value": 4,
                    "yield_unit": "portioner",
                    "average_rating": 4.5,
                    "url": "/recept/havrepannkakor/",
                    "ingredients": [{"name": "mjölk"}],
                }
            ],
        }
    },
    "recipeCategoriesResults": {"results": {"count": 0, "items": []}},
    "relatedResults": {"count": 0, "items": []},
    "relatedQueries": {"count": 1, "items": [{"query": "frysta pannkakor"}]},
}


class FakeClient:
    """Wrapper stand-in: global_search + store lookup + sorting groups."""

    def __init__(self, stores=None, global_raw=None, sorting=None, fail=None):
        self.stores = stores if stores is not None else [TORS]
        self.global_raw = GLOBAL_RAW if global_raw is None else global_raw
        self.sorting = SORTING_PAYLOAD if sorting is None else sorting
        self.fail = fail or set()
        self.global_calls = []
        self.sorting_calls = []
        self.store_info_calls = []

    async def global_search(self, query="", store="253000", **kw):
        self.global_calls.append({"query": query, "store": store, **kw})
        if "global" in self.fail:
            raise CoopAPIError("global search down")
        if kw.get("stores_take", 0) >= 50 and self.global_raw is GLOBAL_RAW:
            # Resolver probe: mirror real upstream store-name search.
            items = [s for s in self.stores if " ".join(query.split()).casefold() in " ".join(s["name"].split()).casefold()] or list(self.stores)
            return {**self.global_raw, "storesResults": {"results": {"count": len(items), "items": items}}}
        return self.global_raw

    async def get_sorting_groups(self, store_ledger_account_number):
        self.sorting_calls.append(store_ledger_account_number)
        if "sorting" in self.fail:
            raise CoopAPIError("sorting groups requires session cookie")
        return self.sorting

    async def get_store_offers(self, ledger_account_number):
        self.sorting_calls.append(ledger_account_number)
        if "sorting" in self.fail:
            raise CoopAPIError("sorting groups requires session cookie")
        return self.sorting

    async def get_store_info(self, ledger_account_number):
        self.store_info_calls.append(ledger_account_number)
        return {"name": "Coop Östra Torget Torshälla", "ledgerAccountNumber": str(ledger_account_number), "city": "Torshälla"}

    async def get_personal_offers(self, store_ledger=None):
        return [{"identifier": "personal-1", "title": "MINA erbjudande"}]

    async def get_favorite_stores(self):
        return []


def _use(client):
    mcp.coop_client = client


# --- store resolution -------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_exact_name_to_ledger():
    c = FakeClient()
    _use(c)
    resolved = await service.resolve_store_ledger(store_name="Coop Östra Torget Torshälla")
    assert resolved == "182300"  # zero-padded: 182300 stays, cf. Jönköping 075900 below


@pytest.mark.asyncio
async def test_resolve_case_and_whitespace_insensitive():
    _use(FakeClient())
    assert await service.resolve_store_ledger(store_name="  coop östra   torget TORSHÄLLA ") == "182300"


@pytest.mark.asyncio
async def test_resolve_partial_unambiguous():
    _use(FakeClient(stores=[TORS, JONK, ESK]))
    assert await service.resolve_store_ledger(store_name="Östra Torget Torshälla") == "182300"


@pytest.mark.asyncio
async def test_resolve_pads_ledger_to_six_digits():
    _use(FakeClient(stores=[JONK]))
    assert await service.resolve_store_ledger(store_name="Coop Östra Torget") == "075900"


@pytest.mark.asyncio
async def test_resolve_ambiguous_partial_raises_with_candidates():
    _use(FakeClient(stores=[TORS, JONK]))
    with pytest.raises(ValueError) as exc:
        await service.resolve_store_ledger(store_name="Östra Torget")
    msg = str(exc.value)
    assert "Coop Östra Torget Torshälla" in msg and "Coop Östra Torget" in msg
    assert "182300" in msg and "075900" in msg


@pytest.mark.asyncio
async def test_resolve_no_match_raises():
    _use(FakeClient(stores=[TORS]))
    with pytest.raises(ValueError, match="No Coop store matched"):
        await service.resolve_store_ledger(store_name="Coop Narnia")


@pytest.mark.asyncio
async def test_resolve_direct_ledger_passes_through_without_search():
    c = FakeClient()
    _use(c)
    assert await service.resolve_store_ledger(store_ledger_account_number="182300") == "182300"
    assert await service.resolve_store_ledger(store_ledger_account_number=75900) == "075900"
    assert c.global_calls == []


@pytest.mark.asyncio
async def test_resolve_rejects_both_and_neither_and_bad_ledger():
    _use(FakeClient())
    with pytest.raises(ValueError):
        await service.resolve_store_ledger(store_name="Coop X", store_ledger_account_number="182300")
    with pytest.raises(ValueError):
        await service.resolve_store_ledger()
    with pytest.raises(ValueError, match="six digits"):
        await service.resolve_store_ledger(store_ledger_account_number="123")


@pytest.mark.asyncio
async def test_resolve_search_api_error_propagates_clearly():
    _use(FakeClient(fail={"global"}))
    with pytest.raises(CoopAPIError):
        await service.resolve_store_ledger(store_name="Coop Östra Torget Torshälla")


# --- store offers -----------------------------------------------------------


@pytest.mark.asyncio
async def test_store_offers_resolves_name_and_structures_deals():
    c = FakeClient()
    _use(c)
    out = await service.get_store_offers(store_name="Coop Östra Torget Torshälla")
    assert c.sorting_calls == ["182300"]
    assert out["store_ledger_account_number"] == "182300"
    assert out["store_name"] == "Coop Östra Torget Torshälla"
    assert len(out["sorting_groups"]) == 1
    group = out["sorting_groups"][0]
    assert group["name"] == "Kött & fågel"
    assert len(group["deals"]) == 2
    deal = group["deals"][0]
    assert deal["name"] == "Kycklingfilé"
    assert deal["brand"] == "Coop"
    assert deal["price"] == "49:95 kr/kg"
    assert deal["is_member_price"] is True
    assert deal["comparison_price"] == "kr/kg"
    assert deal["campaign_id"] == "camp-1"
    assert deal["valid_from"] == "2026-12-07" and deal["valid_to"] == "2026-12-13"
    assert deal["products"][0]["ean"] == "7300156000001"
    assert all("identifier" not in d or d.get("identifier") != "personal-1" for g in out["sorting_groups"] for d in g["deals"])


@pytest.mark.asyncio
async def test_store_offers_empty_result():
    _use(FakeClient(sorting=[]))
    out = await service.get_store_offers(store_ledger_account_number="182300")
    assert out["sorting_groups"] == [] and out["offers_count"] == 0


@pytest.mark.asyncio
async def test_store_offers_api_error_propagates():
    _use(FakeClient(fail={"sorting"}))
    with pytest.raises(CoopAPIError):
        await service.get_store_offers(store_name="Coop Östra Torget Torshälla")


# --- store tools keep working with direct ledger ----------------------------


@pytest.mark.asyncio
async def test_store_info_accepts_name_and_ledger():
    c = FakeClient()
    _use(c)
    by_ledger = await service.get_store_info(ledger_account_number="182300")
    assert by_ledger["ledger_account_number"] == "182300"
    by_name = await service.get_store_info(store_name="Coop Östra Torget Torshälla")
    assert by_name["ledger_account_number"] == "182300"
    assert c.store_info_calls[-1] == "182300"


@pytest.mark.asyncio
async def test_sorting_groups_accepts_name():
    c = FakeClient()
    _use(c)
    out = await service.get_sorting_groups(store_name="Coop Östra Torget Torshälla")
    assert c.sorting_calls == ["182300"]
    assert out["store_ledger_account_number"] == "182300"
    assert out["sorting_groups"][0]["name"] == "Kött & fågel"


# --- global search ----------------------------------------------------------


@pytest.mark.asyncio
async def test_global_search_maps_all_categories():
    client = FakeClient()
    _use(client)
    out = await service.global_search(query="pannkakor")
    assert out["counts"] == {"products": 21, "stores": 1, "recipes": 150, "editorial": 1, "pointshop": 1, "recipe_categories": 0, "related": 0}
    prod = out["products"][0]
    assert prod["type"] == "Product" and prod["name"] == "Pannkakor 16-pack" and prod["price"] == 52.01 and prod["ean"] == "111"
    assert out["stores"][0]["ledger_account_number"] == "182300"
    assert out["stores"][0]["city"] == "Torshälla"
    rec = out["recipes"][0]
    assert rec["type"] == "RecipesEntity" and rec["cooking_time_minutes"] == 30 and rec["servings"] == 4
    assert rec["url"] == "https://www.coop.se/recept/havrepannkakor/"
    assert out["articles"][0]["type"] == "EditorialContentEntity"
    assert out["pointshop"][0]["points"] == 2000
    assert out["related_queries"] == ["frysta pannkakor"]


@pytest.mark.asyncio
async def test_global_search_empty_results():
    raw = {
        "results": {"count": 0, "items": []},
        "storesResults": {"results": {"count": 0, "items": []}},
        "recipesResults": {"results": {"count": 0, "items": []}},
        "editorialContentResults": {"results": {"count": 0, "items": []}},
        "pointshopResults": {"results": {"count": 0, "items": []}},
        "recipeCategoriesResults": {"results": {"count": 0, "items": []}},
        "relatedResults": {"count": 0, "items": []},
        "relatedQueries": {"count": 0, "items": []},
    }
    _use(FakeClient(global_raw=raw))
    out = await service.global_search(query="ingenting")
    assert out["products"] == [] and out["stores"] == [] and out["counts"]["products"] == 0


@pytest.mark.asyncio
async def test_global_search_rejects_empty_query_and_bad_takes():
    _use(FakeClient())
    with pytest.raises(ValueError):
        await service.global_search(query="   ")
    with pytest.raises(ValueError):
        await service.global_search(query="mjölk", results_take=0)
    with pytest.raises(ValueError):
        await service.global_search(query="mjölk", results_take=999)


@pytest.mark.asyncio
async def test_global_search_api_error_propagates():
    _use(FakeClient(fail={"global"}))
    with pytest.raises(CoopAPIError):
        await service.global_search(query="mjölk")


@pytest.mark.asyncio
async def test_mcp_tools_registered_and_error_shapes():
    names = {t.name for t in await mcp.list_tools()}
    assert {"get_store_offers", "global_search"} <= names


@pytest.mark.asyncio
async def test_global_search_store_param_resolution():
    c = FakeClient()
    _use(c)
    await service.global_search(query="mjölk", store_name="Coop Östra Torget Torshälla")
    assert c.global_calls[-1]["store"] == "182300"
    await service.global_search(query="mjölk", store="075900")
    assert c.global_calls[-1]["store"] == "075900"
