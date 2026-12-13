"""Hardening regressions: Swedish nut/milk compounds, plurals, sort direction,
string ratings, exclusion diagnostics. Failing-first for the ICA-comparison fixes."""

import asyncio

from coop_mcp.coop_api import CoopAsyncClient, _cond_match, _item_rating, _term_matches

# ---------- _term_matches: nuts / milk / plurals ----------


def _ing(value):
    return {"field": "ingredients", "value": value}


def _item(*ingredients, **kw):
    base = {"id": kw.get("id", "1"), "name": kw.get("name", "Rätt"), "ingredients": list(ingredients), "categories": kw.get("categories", ["Middag"])}
    return base


def test_nuts_family_matches_compounds():
    for cand in ("jordnötter", "jordnötssmör", "valnötter", "valnötskross", "hasselnötter", "blandade nötter", "mandlar", "cashewnötter"):
        assert _term_matches("nötter", cand), cand
    assert _term_matches("jordnöt", "jordnötter")
    assert _term_matches("mandlar", "mandel")
    assert _cond_match(_item("jordnötssmör"), _ing("nötter"))


def test_nuts_bare_not_false_friends():
    # bare "nöt" stays exact-only: spice/coconut are not in the nut family
    assert not _term_matches("nöt", "valnötter")
    assert not _term_matches("nöt", "muskatnöt")
    assert not _term_matches("nöt", "kokosnöt")
    assert not _term_matches("nötter", "muskatnöt")
    assert not _term_matches("nötter", "kokosmjölk")
    # beef is not nuts (found live: nötfärs matched via bare nöt-prefix)
    assert not _term_matches("nötter", "nötfärs")
    assert not _term_matches("nötter", "nötkött")
    assert _term_matches("nötter", "blandade nötter")
    assert _term_matches("nötter", "nötterkross")


def test_milk_family_precise():
    for cand in ("mjölk", "filmjölk", "surmjölk", "lättmjölk", "standardmjölk", "mjölkdryck", "mjölkchoklad"):
        assert _term_matches("mjölk", cand), cand
    # plant milks and derived dairy are separate terms, never matched by "mjölk"
    for cand in ("havremjölk", "sojamjölk", "kokosmjölk", "mandelmjölk", "rismjölk", "växtdryck", "grädde", "vispgrädde", "ost", "smör", "yoghurt"):
        assert not _term_matches("mjölk", cand), cand


def test_security_review_bypasses_closed():
    # kokosnötter must not match generic nut exclusion (coconut != tree nuts here)
    assert not _term_matches("nötter", "kokosnötter")
    assert not _term_matches("nötter", "muskatnötspulver")
    # "mjölkfri" products are free-from, not cow's milk
    assert not _term_matches("mjölk", "mjölkfri havredryck")
    assert not _term_matches("mjölk", "mjölkfritt")
    # head nouns compound-match: excluding kött/färs/filé must catch compounds
    assert _term_matches("kött", "köttfärs")
    assert _term_matches("kött", "nötkött")
    assert _term_matches("färs", "nötfärs")
    assert _term_matches("filé", "kycklingfilé")
    # but bare nöt stays exact-only (documented: use nötter/nötkött)
    assert not _term_matches("nöt", "nötfärs")


def test_plural_symmetry():
    assert _term_matches("tomater", "tomat")
    assert _term_matches("tomater", "körsbärstomater")
    assert _term_matches("kycklingar", "kycklingfilé")
    assert _term_matches("vitlökar", "vitlök") or _term_matches("vitlök", "vitlökar")


def test_free_text_must_not_no_bare_nut_bypass():
    # plain-string conditions go through _term_matches now, not raw substring:
    # free-text "nöt" must not match valnötter (bare-noun guard), unlike substring path
    assert not _cond_match(_item("valnötter"), "nöt")
    assert _cond_match(_item("valnötter"), {"field": "ingredients", "value": "nötter"})
    assert _cond_match(_item("kyckling"), "kyckling")


# ---------- sorting: string ratings, direction, name collation, missing last ----------


def test_string_rating_parsed():
    assert _item_rating({"average_rating": "4.5", "number_of_votes": 3}) == 4.5
    assert _item_rating({"average_rating": "4,5", "number_of_votes": "3"}) == 4.5
    assert _item_rating({"average_rating": "4.5", "number_of_votes": 0}) is None
    assert _item_rating({"average_rating": 0, "number_of_votes": 5}) is None


SORT_ITEMS = [
    {"id": "a", "name": "Örtig lax", "cooking_time": "1 timme", "average_rating": "3.0", "number_of_votes": 4, "ingredients": ["lax"]},
    {"id": "b", "name": "Kyckling", "cooking_time": "20 min", "average_rating": 5, "number_of_votes": 9, "ingredients": ["kyckling"]},
    {"id": "c", "name": "", "cooking_time": "", "average_rating": 0, "number_of_votes": 0, "ingredients": ["ris"]},
    {"id": "d", "name": "Ångad broccoli", "cooking_time": "10 min", "average_rating": "4,5", "number_of_votes": 2, "ingredients": ["broccoli"]},
]


class FakeUpstream:
    class _Result:
        def __init__(self, raw):
            self.raw = raw

    def __init__(self, items):
        self._items = items

    async def search_recipes(self, query="", categories=None, skip=0, take=100):
        return self._Result({"results": {"count": len(self._items), "items": list(self._items), "facets": []}})


def _search(items, **kwargs):
    w = CoopAsyncClient()
    w._client = FakeUpstream(items)
    return asyncio.run(w.search_recipes(**kwargs))


def _ids(raw):
    return [i["id"] for i in raw["results"]["items"]]


def test_sort_rating_string_values_unrated_last():
    out = _search(SORT_ITEMS, sort_by="rating")
    # 5.0 (b), 4.5 string-comma (d), 3.0 string (a), unrated (c) last
    assert _ids(out) == ["b", "d", "a", "c"], _ids(out)
    assert out["results"]["active_sort"] == {"field": "rating", "direction": "desc"}


def test_sort_rating_ascending_keeps_unrated_last():
    out = _search(SORT_ITEMS, sort_by="rating", sort_direction="asc")
    assert _ids(out) == ["a", "d", "b", "c"], _ids(out)
    assert out["results"]["active_sort"] == {"field": "rating", "direction": "asc"}


def test_sort_time_directions_unknown_last():
    assert _ids(_search(SORT_ITEMS, sort_by="cooking_time")) == ["d", "b", "a", "c"]
    assert _ids(_search(SORT_ITEMS, sort_by="cooking_time", sort_direction="desc")) == ["a", "b", "d", "c"]


def test_sort_name_swedish_missing_last():
    out = _search(SORT_ITEMS, sort_by="name")
    # Kyckling, Ångad broccoli (å after z), Örtig lax (ö after å), missing name last
    assert _ids(out) == ["b", "d", "a", "c"], _ids(out)
    out_desc = _search(SORT_ITEMS, sort_by="name", sort_direction="desc")
    assert _ids(out_desc) == ["a", "d", "b", "c"]  # missing still last


def test_sort_ties_deterministic():
    items = [
        {"id": "2", "name": "Samma", "cooking_time": "20 min", "average_rating": 4, "number_of_votes": 1, "ingredients": []},
        {"id": "1", "name": "Samma", "cooking_time": "20 min", "average_rating": 4, "number_of_votes": 1, "ingredients": []},
    ]
    assert _ids(_search(items, sort_by="rating")) == ["1", "2"]
    assert _ids(_search(items, sort_by="cooking_time")) == ["1", "2"]


def test_sort_relevance_and_invalid_direction():
    assert _ids(_search(SORT_ITEMS, sort_by="relevance")) == ["a", "b", "c", "d"]
    try:
        _search(SORT_ITEMS, sort_by="rating", sort_direction="sideways")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


# ---------- exclusion diagnostics ----------


def test_exclusion_diagnostics_and_still_present_empty():
    items = [
        {"id": "1", "name": "Vitlökspasta", "ingredients": ["pasta", "vitlöksklyftor"]},
        {"id": "2", "name": "Nötkaka", "ingredients": ["mjöl", "jordnötter"]},
        {"id": "3", "name": "Ren pasta", "ingredients": ["pasta", "tomat"]},
        {"id": "4", "name": "Mystisk", "ingredients": []},
    ]
    out = _search(items, must_not=[{"field": "ingredients", "value": "vitlök"}, {"field": "ingredients", "value": "nötter"}], limit=50)
    res = out["results"]
    assert _ids(out) == ["3", "4"]
    assert res["excluded_count"] == 2
    assert res["exclusion_matches"] and len(res["exclusion_matches"]) == 2
    by_id = {m["recipe_id"]: m for m in res["exclusion_matches"]}
    assert by_id["1"]["matched_terms"] == ["vitlök"]
    assert by_id["1"]["matched_ingredients"] == ["vitlöksklyftor"]
    assert by_id["2"]["matched_terms"] == ["nötter"]
    assert res["excluded_terms_still_present"] == []
    assert res["recipes_without_ingredient_data"] == 1  # id 4: no ingredients != safe


def test_exclusion_diagnostics_capped():
    items = [{"id": str(i), "name": f"R{i}", "ingredients": ["vitlök"]} for i in range(55)]
    out = _search(items, must_not=[{"field": "ingredients", "value": "vitlök"}], limit=50)
    res = out["results"]
    assert res["excluded_count"] == 55
    assert len(res["exclusion_matches"]) == 50
    assert res["exclusion_truncated"] is True
    assert res["filtered_count"] == 0


def test_property_no_excluded_term_in_final_results():
    items = [
        {"id": "1", "name": "A", "ingredients": ["valnötter", "mjöl"]},
        {"id": "2", "name": "B", "ingredients": ["havremjölk", "mjöl"]},
        {"id": "3", "name": "C", "ingredients": ["filmjölk", "mjöl"]},
    ]
    out = _search(items, must_not=[{"field": "ingredients", "value": "nötter"}, {"field": "ingredients", "value": "mjölk"}], limit=50)
    kept = [i["id"] for i in out["results"]["items"]]
    assert kept == ["2"]  # havremjölk recipe survives both exclusions
    for it in out["results"]["items"]:
        for ing in it["ingredients"]:
            assert not _term_matches("nötter", ing) and not _term_matches("mjölk", ing)
