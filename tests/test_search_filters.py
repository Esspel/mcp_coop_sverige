"""Tests for client-side search filtering, normalization, compare, facets."""

import asyncio

from coop_mcp import service
from coop_mcp.coop_api import CoopAsyncClient, _cond_match, _facet_group_values, _parse_minutes
from coop_mcp.mcp_server import mcp

ITEMS = [
    {
        "id": "1",
        "name": "Kycklinggryta",
        "preamble": "Krämig gryta",
        "image_url": "http://x/1.jpg",
        "cooking_time": "30 minuter",
        "yield_value": 4,
        "average_rating": 4.5,
        "number_of_votes": 10,
        "categories": ["Middag", "Enkel", "Glutenfritt"],
        "ingredients": ["kyckling", "potatis", "morot"],
    },
    {
        "id": "2",
        "name": "Laxsoppa",
        "cooking_time": "",
        "total_time": "45 minuter",
        "yield_value": 4,
        "average_rating": 0,
        "number_of_votes": 0,
        "categories": ["Middag", "Laktosfritt"],
        "ingredients": ["lax", "svamp"],
    },
    {
        "id": "1",
        "name": "Kycklinggryta (dubblett)",
        "categories": ["Middag"],
        "ingredients": ["kyckling"],
    },
    {
        "id": "3",
        "name": "Pannkakor",
        "cooking_time": "20 min",
        "yield_value": 10,
        "categories": ["Frukost", "vegetariskt (lakto-ovo)"],
        "ingredients": ["vetemjöl", "ägg"],
    },
]


class FakeUpstream:
    """Mimics coop-api search_recipes(query, categories) -> object with .raw."""

    class _Result:
        def __init__(self, raw):
            self.raw = raw

    async def search_recipes(self, query="", categories=None):
        items = list(ITEMS)
        if categories:
            items = [i for i in items if any(c in (i.get("categories") or []) for c in categories)]
        return self._Result({"results": {"count": 150, "items": items, "facets": []}})


def _wrapper():
    w = CoopAsyncClient()
    w._client = FakeUpstream()
    return w


def _search(**kwargs):
    return asyncio.run(_wrapper().search_recipes(**kwargs))


def _ids(raw):
    return [i["id"] for i in raw["results"]["items"]]


def test_parse_minutes_formats():
    assert _parse_minutes("30 minuter") == 30
    assert _parse_minutes("45 min") == 45
    assert _parse_minutes("1 timme 15 min") == 75
    assert _parse_minutes("") is None
    assert _parse_minutes(None) is None
    assert _parse_minutes(30) == 30


def test_cond_match_fields():
    item = ITEMS[0]
    assert _cond_match(item, {"field": "ingredients", "value": "kyckling"})
    assert _cond_match(item, {"field": "categories", "value": "Glutenfritt"})
    assert _cond_match(item, {"field": "special_diet", "value": "glutenfritt"})
    assert _cond_match(item, "potatis")  # free text
    assert not _cond_match(item, {"field": "ingredients", "value": "svamp"})


def test_ingredients_or_and_time_and_rating_filters():
    assert _ids(_search(ingredients=["lax", "kyckling"])) == ["1", "2"]  # duplicate id "1" deduped at fetch
    assert _ids(_search(max_time_minutes=30)) == ["1", "3"]  # unknown time excluded, not 0
    assert _ids(_search(min_rating=4.0)) == ["1"]  # vote-less 0 rating is unrated, excluded


def test_must_should_must_not():
    assert _ids(_search(must=[{"field": "categories", "value": "Middag"}, {"field": "ingredients", "value": "kyckling"}])) == ["1"]
    assert _ids(_search(should=[{"field": "ingredients", "value": "lax"}, {"field": "ingredients", "value": "kyckling"}])) == ["1", "2"]
    assert _ids(_search(must_not=[{"field": "ingredients", "value": "svamp"}])) == ["1", "3"]
    assert _ids(_search(special_diet=["Glutenfritt"])) == ["1"]
    assert _ids(_search(difficulty="Enkel")) == ["1"]


def test_exclude_ids_sort_and_limit_keep_total():
    raw = _search(exclude_ids=["1"], limit=1)
    assert raw["results"]["count"] == 150  # upstream total preserved
    assert _ids(raw) == ["2"]
    assert _ids(_search(sort_by="rating"))[0] == "1"  # rated before unrated
    assert _ids(_search(sort_by="cooking_time"))[:2] == ["3", "1"]


def test_normalize_dedupes_and_separates_total_returned():
    out = service._normalize_search_response({"results": {"count": 150, "items": ITEMS, "facets": [{"x": 1}]}})
    assert out["total"] == 150
    assert out["returned"] == 3
    assert [r["id"] for r in out["recipes"]] == ["1", "2", "3"]
    first = out["recipes"][0]
    assert first["image_url"] and first["image"] == first["image_url"]
    assert first["cooking_time_minutes"] == 30
    assert first["url"].startswith("https://www.coop.se")


def test_normalize_detail_real_shape():
    detail = {
        "id": 16860,
        "name": "Havrepannkakor",
        "preamble": "Matiga pannkakor",
        "imageUrl": "http://x/753899.jpg",
        "yieldValue": 4.0,
        "numberOfServings": None,
        "cookingTime": "30 min",
        "avgRating": 4.16,
        "numberOfVotes": 6,
        "proteinGram": 0.0,
        "cookingInstructions": "<p>Blanda allt.</p><p>Stek pannkakor.</p>",
        "categories": [{"order": 0, "categories": ["Typ av rätt", "Pannkakor"]}],
        "recipePart": [{"name": None, "ingredients": [{"name": "havredryck", "quantity": "6.0", "unit": "dl"}, {"name": "smör", "quantity": "0.0", "unit": ""}]}],
    }
    out = service._normalize_detail_response(detail)
    assert out["image"] == "https://x/753899.jpg"  # http upstream normalized for HTTPS iframe
    assert out["servings"] == 4.0
    assert out["cooking_time_minutes"] == 30
    assert out["instructions"] == ["Blanda allt.", "Stek pannkakor."]
    # Facet group label ("Typ av rätt") is dropped; only real categories remain.
    assert out["categories"] == ["Pannkakor"]
    assert out["nutrition"] == {}  # all-zero nutrition treated as not provided
    assert out["ingredients"][0]["quantity_min"] == 6.0
    assert out["ingredients"][1]["scalable"] is False  # missing quantity, not zero-scalable
    assert out["ingredient_groups"][0]["ingredients"][0]["name"] == "havredryck"


class _CompareClient:
    async def get_recipe_by_id(self, recipe_id):
        data = {
            "1": {"id": "1", "externalId": "1", "name": "A", "servings": 4, "cookingTime": "30 min", "ingredients": [{"name": "salt", "quantity": "1", "unit": "tsk"}]},
            "2": {"id": "2", "externalId": "2", "name": "B", "servings": 2, "cookingTime": "30 min", "ingredients": [{"name": "salt", "quantity": "1", "unit": "tsk"}, {"name": "socker", "quantity": "2", "unit": "dl"}]},
        }
        return data[str(recipe_id)]


def test_compare_common_and_differences():
    mcp.coop_client = _CompareClient()
    out = asyncio.run(service.compare_recipes(recipe_ids=["1", "2"]))
    assert out["count"] == 2
    assert out["comparison"]["common"]["cooking_time_minutes"] == 30
    assert out["comparison"]["common"]["shared_ingredients"] == ["salt"]
    assert out["comparison"]["differences"]["servings"] == {"1": 4, "2": 2}
    assert out["recipes"][0]["ingredients_count"] == 1


class _CompareClientRich:
    """Two recipes: shared normalized difficulty/climate/categories; rating 0 on one."""

    async def get_recipe_by_id(self, recipe_id):
        base = {"externalId": str(recipe_id), "yieldValue": 4.0, "cookingTime": "30 min"}
        data = {
            "1": {
                **base,
                "name": "A",
                "difficulty": "Enkel",
                "avgRating": 4.2,
                "numberOfVotes": 10,
                "climateImpactKg": 1.41,
                "categories": [{"order": 0, "categories": ["Typ av rätt", "Middag"]}],
                "ingredients": [{"name": " Salt ", "quantity": "1", "unit": "tsk"}],
            },
            "2": {
                **base,
                "name": "B",
                "difficulty": "enkel ",
                "avgRating": 0,
                "numberOfVotes": 0,
                "climateImpactKg": 1.41,
                "categories": [{"order": 0, "categories": ["Typ av rätt", "Middag", "Fest"]}],
                "ingredients": [{"name": "salt", "quantity": "1", "unit": "tsk"}, {"name": "socker", "quantity": "1", "unit": "dl"}],
            },
        }
        return data[str(recipe_id)]


def test_compare_normalized_shared_and_zero_rating():
    mcp.coop_client = _CompareClientRich()
    out = asyncio.run(service.compare_recipes(recipe_ids=["1", "2"]))
    common = out["comparison"]["common"]
    diffs = out["comparison"]["differences"]
    assert common["difficulty"] == "Enkel"  # normalized equality ("enkel " == "Enkel")
    assert common["climate_impact_kg"] == 1.41
    assert common["shared_ingredients"] == ["salt"]  # " Salt " normalized
    assert common["shared_categories"] == ["Middag"]
    # rating 0 on recipe 2 = missing -> never common, reported as difference
    assert "rating" not in common
    assert "rating" in diffs


REAL_FACETS = {
    "results": {
        "facets": [
            {
                "name": "categories",
                "items": [
                    {"item": "Typ av rätt", "categories": [{"item": "Pannkakor", "categories": [{"item": "Plättar"}]}, {"item": "Middag"}]},
                    {"item": "Specialkost", "categories": [{"item": "Glutenfritt"}, {"item": "Nötfritt"}]},
                    {"item": "Måltid", "categories": [{"item": "Frukost"}, {"item": "Middag"}]},
                ],
            }
        ]
    }
}


def test_detail_instructions_prefer_raw_cooking_instructions():
    # Upstream model pre-joins `instructions` into one tag-stripped string;
    # the splitter must see raw cookingInstructions with real boundaries.
    detail = {
        "id": 1,
        "name": "X",
        "yieldValue": 2.0,
        "instructions": ["Steg ett.Steg två.Servera."],
        "cookingInstructions": "<p>Steg ett.</p><p>Steg två.</p><p>Servera.</p>",
        "ingredients": [{"name": "salt", "quantity": "1", "unit": "tsk"}],
    }
    out = service._normalize_detail_response(detail)
    assert out["instructions"] == ["Steg ett.", "Steg två.", "Servera."]


def test_detail_instructions_list_of_dicts_preserved():
    detail = {
        "id": 1,
        "name": "X",
        "yieldValue": 2.0,
        "cookingInstructions": [{"text": "Första steget."}, {"description": "Andra steget."}],
        "ingredients": [{"name": "salt", "quantity": "1", "unit": "tsk"}],
    }
    out = service._normalize_detail_response(detail)
    assert out["instructions"] == ["Första steget.", "Andra steget."]


def test_detail_categories_dedupe_and_label_drop():
    detail = {
        "id": 1,
        "name": "X",
        "yieldValue": 2.0,
        "categories": [
            {"order": 0, "categories": ["Typ av rätt", "Pannkakor", "pannkakor"]},
            {"order": 0, "categories": ["specialkost", "Glutenfritt"]},
            {"order": 0, "categories": ["Typ av rätt", "Middag"]},
        ],
        "ingredients": [{"name": "salt", "quantity": "1", "unit": "tsk"}],
    }
    out = service._normalize_detail_response(detail)
    # group labels dropped (case-insensitive), values deduped case-insensitively
    assert out["categories"] == ["Pannkakor", "Glutenfritt", "Middag"]


def test_detail_energy_per_serving_and_climate():
    # Live-probe shape (Halloumi Stroganoff): energyValueKcal is whole-recipe
    # kcal (7205 / 4 servings); climateImpactKg per serving.
    detail = {
        "id": 2334179,
        "name": "Halloumi Stroganoff",
        "yieldValue": 4.0,
        "energyValueKcal": 7205,
        "energyValueKj": 1722,
        "proteinGram": 88.97,
        "climateImpactKg": 2.21,
        "ingredients": [{"name": "halloumi", "quantity": "400", "unit": "g"}],
    }
    out = service._normalize_detail_response(detail)
    assert out["nutrition"]["calories_per_serving"] == round(7205 / 4)
    assert out["calories_per_serving"] == round(7205 / 4)
    assert out["climate_impact_kg"] == 2.21
    assert out["nutrition"]["climate_impact_kg"] == 2.21  # UI reads nutrition.climate_impact_kg
    # Raw fields exposed via passthrough (kJ derivable by consumers).
    assert out["energy_value_kj"] == 1722


def test_detail_energy_zero_omitted():
    detail = {"id": 1, "name": "X", "yieldValue": 4.0, "energyValueKcal": 0, "energyValueKj": 0, "ingredients": []}
    out = service._normalize_detail_response(detail)
    assert "calories_per_serving" not in out["nutrition"]
    assert out["calories_per_serving"] is None
    assert out["climate_impact_kg"] is None


def test_detail_full_passthrough_no_field_dropped():
    detail = {
        "id": 1,
        "name": "X",
        "yieldValue": 4.0,
        "climateImpactKg": 1.41,
        "saturatedFatGram": 3.5,
        "saltGram": 0.8,
        "proteinPercent": 12,
        "futureField": 42,
        "ingredients": [{"name": "salt", "quantity": "1", "unit": "tsk"}],
    }
    out = service._normalize_detail_response(detail)
    assert out["future_field"] == 42
    assert out["saturated_fat_gram"] == 3.5
    assert out["salt_gram"] == 0.8
    assert out["protein_percent"] == 12
    assert out["climate_impact_kg"] == 1.41


def test_detail_passthrough_curated_wins():
    detail = {
        "id": 1,
        "name": "X",
        "yieldValue": 4.0,
        "energyValueKcal": 4000,
        "cookingInstructions": "<p>Ett.</p><p>Två.</p>",
        "instructions": ["Ett.Två."],
        "ingredients": [{"name": "salt", "quantity": "1", "unit": "tsk"}],
    }
    out = service._normalize_detail_response(detail)
    # Curated split steps + converted kcal, not raw counterparts.
    assert out["instructions"] == ["Ett.", "Två."]
    assert out["calories_per_serving"] == 1000


def test_search_item_climate_passthrough():
    data = {"results": {"count": 1, "items": [{"id": "1", "name": "Frasvåfflor", "climate_impact_kg": 1.41, "salt_gram": 0.5}], "facets": []}}
    out = service._normalize_search_response(data)
    r = out["recipes"][0]
    assert r["climate_impact_kg"] == 1.41
    assert r["salt_gram"] == 0.5


def test_real_nested_facets():
    assert _facet_group_values(REAL_FACETS, "Typ av rätt") == ["Plättar", "Pannkakor", "Middag"]
    assert CoopAsyncClient.extract_special_diets(REAL_FACETS) == ["Glutenfritt", "Nötfritt"]
    assert "Plättar" in CoopAsyncClient.extract_categories(REAL_FACETS)


def test_service_search_passes_exclude_ids_and_unknown_time():
    class _Client:
        async def search_recipes(self, **kwargs):
            assert kwargs["exclude_ids"] == ["9"]
            return {"results": {"count": 7, "items": ITEMS[:1], "facets": []}}

    mcp.coop_client = _Client()
    out = asyncio.run(service.search_recipes(query="x", exclude_ids=["9"]))
    assert out["total"] == 7 and out["returned"] == 1
