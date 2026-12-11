"""Pagination, filter-semantics and Swedish ingredient matching (mocked upstream)."""

import asyncio
import unicodedata

from coop_mcp.coop_api import CoopAsyncClient, _cond_match


def _item(i, name, ingredients, categories=None):
    return {"id": str(i), "name": name, "categories": categories or ["Middag"], "ingredients": ingredients}


# Real kebab ids (fixture data, not live calls). Subset covering the reported cases.
KEBAB = [
    _item(4280651, "Kebabgryta", ["basmatiris", "kebabkött", "vitlöksklyfta", "grädde"], ["Middag", "Nötkött"]),
    _item(5825648, "Kebabbiffar med couscous", ["couscous", "ägg", "köttfärs", "vitlökspulver"], ["Middag", "Köttfärs", "Fläsk"]),
    _item(4850923, "Kebabrulle i libabröd", ["kebabkött", "libabröd", "vitlöksklyfta"], ["Middag"]),
    _item(537453, "Koreansk kebab", ["lövbiff", "vitlöksklyfta", "pitabröd"], ["Middag", "Lövbiff"]),
    _item(7152378, "Kebab med syrlig rödkål", ["kebabkött", "pitabröd", "rödkål"], ["Middag"]),
    _item(4760710, "Kycklingmacka teriyaki", ["kycklingfilé", "kycklingfiléer", "teriyakisås"], ["Middag", "Kyckling"]),
    _item(159599, "Pitabröd grundrecept", ["jäst", "vatten", "vetemjöl", "salt"], ["Bröd"]),
    _item(7028159, 'Jiray "Kebabspotting" Seropians hemgjorda kebab', ["entrecôte", "pitabröd", "vitlöksklyfta"], ["Middag"]),
    _item(3060301, "Ungersk kebab", ["nötfärs", "vitlöksklyfta", "pitabröd"], ["Middag"]),
    _item(225966, "Kebabklubbor med potatisklyftor och tomatsalsa", ["potatis", "potatisar", "nötfärs", "vitlöksklyfta"], ["Middag"]),
    _item(680763, "Kebabkryddad entrecôte på spett", ["entrecôte", "spiskummin"], ["Middag"]),
]


class FakePagingUpstream:
    """search_recipes(query, categories, skip, take) -> object with .raw; skip/take paginate a 23-item set."""

    class _Result:
        def __init__(self, raw):
            self.raw = raw

    def __init__(self, fail_from=None, dup_page=False):
        self.calls = []
        self.fail_from = fail_from
        self.dup_page = dup_page

    async def search_recipes(self, query="", categories=None, skip=0, take=None):
        self.calls.append((query, categories, skip, take))
        if self.fail_from is not None and skip >= self.fail_from:
            raise RuntimeError("upstream page failed")
        items = KEBAB
        total = 11
        if take is None:
            page = items
        elif self.dup_page and skip:
            page = items[:take]  # upstream bug: repeats first page (overlap)
        else:
            page = items[skip : skip + take]
        return self._Result({"results": {"count": total, "items": [dict(i) for i in page], "facets": []}})


def _wrapper(up=None):
    w = CoopAsyncClient()
    up = up or FakePagingUpstream()
    w._client = up
    return w, up


def _search(up=None, **kwargs):
    w, up = _wrapper(up)
    raw = asyncio.run(w.search_recipes(query="kebab", **kwargs))
    return raw, up


def _ids(raw):
    return [i["id"] for i in raw["results"]["items"]]


def _names(raw):
    return [i["name"] for i in raw["results"]["items"]]


# ---- pagination ---------------------------------------------------------------


def test_pagination_fetches_all_pages_before_filtering():
    raw, up = _search(limit=50, should=[{"field": "ingredients", "values": ["Kyckling", "Nötkött"]}])
    names = _names(raw)
    # beef (nötfärs/entrecôte) + chicken recipes across ALL pages, not just page 1
    assert "Kycklingmacka teriyaki" in names
    assert "Ungersk kebab" in names  # nötfärs, page 2 in default-16-less paging? KEBAB is 11 items -> 1 page at take=50
    assert raw["results"]["upstream_total"] == 11
    assert raw["results"]["returned_count"] == 11
    assert raw["results"]["count_is_partial"] is False
    assert len(up.calls) >= 1


def test_pagination_caps_and_marks_partial():
    # upstream reports 11 but cap pages at 1 -> partial, completed=False
    raw, _ = _search(limit=50, max_pages=1, page_size=4)
    res = raw["results"]
    assert res["returned_count"] == 4
    assert res["upstream_total"] == 11
    assert res["count_is_partial"] is True
    assert res["pagination_complete"] is False


def test_pagination_dedupes_overlapping_pages():
    raw, _ = _search(up=FakePagingUpstream(dup_page=True), limit=50, page_size=4)
    ids = _ids(raw)
    assert len(ids) == len(set(ids))
    assert raw["results"]["duplicates_removed"] >= 1


def test_pagination_partial_failure_reported_not_raised():
    raw, _ = _search(up=FakePagingUpstream(fail_from=4), limit=50, page_size=4)
    res = raw["results"]
    assert res["pagination_complete"] is False
    assert res["count_is_partial"] is True
    assert res["returned_count"] == 4
    assert res["pagination_error"]


def test_no_filter_no_pagination_needed_still_complete():
    raw, _ = _search(limit=50)
    assert raw["results"]["returned_count"] == 11
    assert raw["results"]["count_is_partial"] is False


# ---- must/should/must_not semantics ------------------------------------------


def test_only_must():
    raw, _ = _search(must=[{"field": "ingredients", "value": "kyckling"}], limit=50)
    assert _names(raw) == ["Kycklingmacka teriyaki"]


def test_only_must_not():
    raw, _ = _search(must_not=[{"field": "ingredients", "value": "vitlök"}], limit=50)
    names = _names(raw)
    assert "Pitabröd grundrecept" in names
    assert "Kycklingmacka teriyaki" in names  # no vitlök ingredient
    assert "Kebabgryta" not in names
    assert "Kebabbiffar med couscous" not in names  # vitlökspulver counts


def test_only_should():
    raw, _ = _search(should=[{"field": "ingredients", "value": "kyckling"}, {"field": "ingredients", "value": "nötfärs"}], limit=50)
    assert set(_names(raw)) == {"Kycklingmacka teriyaki", "Ungersk kebab", "Kebabklubbor med potatisklyftor och tomatsalsa", "Kebabbiffar med couscous"}  # köttfärs is a nötfärs-family alias member


def test_should_values_list_is_or():
    raw, _ = _search(should=[{"field": "ingredients", "values": ["Kyckling", "Nötkött"]}], limit=50)
    names = _names(raw)
    assert "Kycklingmacka teriyaki" in names
    assert "Ungersk kebab" in names  # nötfärs aliases to nötkött
    assert "Kebabklubbor med potatisklyftor och tomatsalsa" in names
    assert "Kebab på spett" not in names and "Kebabgryta" not in names  # kebabkött not asserted as beef


def test_must_and_must_not_combined():
    raw, _ = _search(must=[{"field": "ingredients", "value": "kyckling"}], must_not=[{"field": "ingredients", "value": "vitlök"}], limit=50)
    assert _names(raw) == ["Kycklingmacka teriyaki"]


def test_all_three_groups_combined():
    raw, _ = _search(
        must=[{"field": "categories", "value": "Middag"}],
        should=[{"field": "ingredients", "value": "nötfärs"}, {"field": "ingredients", "value": "kyckling"}],
        must_not=[{"field": "ingredients", "value": "vitlök"}],
        limit=50,
    )
    assert _names(raw) == ["Kycklingmacka teriyaki"]  # Ungersk/Kebabklubbor have vitlök


def test_multiple_must_conditions_are_and():
    raw, _ = _search(must=[{"field": "ingredients", "value": "pitabröd"}, {"field": "ingredients", "value": "entrecôte"}], limit=50)
    assert _names(raw) == ['Jiray "Kebabspotting" Seropians hemgjorda kebab']


def test_empty_and_null_groups_exclude_nothing():
    assert len(_ids(_search(must=[], should=[], must_not=None, limit=50)[0])) == 11
    assert len(_ids(_search(must=None, should=None, must_not=[], limit=50)[0])) == 11


def test_null_entries_in_group_ignored():
    raw, _ = _search(must=[None, {"field": "ingredients", "value": "kyckling"}], limit=50)
    assert _names(raw) == ["Kycklingmacka teriyaki"]


# ---- ingredient matching -------------------------------------------------------


def test_ingredient_case_whitespace_unicode():
    item = _item(1, "X", ["  Kycklingfilé "])
    decomposed = unicodedata.normalize("NFD", "kycklingfilé")
    assert _cond_match(item, {"field": "ingredients", "value": "KYCKLINGFILÉ"})
    assert _cond_match(item, {"field": "ingredients", "value": "  kycklingfilé  "})
    assert _cond_match(item, {"field": "ingredients", "value": decomposed})


def test_ingredient_plural_and_compound():
    assert _cond_match(_item(1, "X", ["kycklingfiléer"]), {"field": "ingredients", "value": "kyckling"})
    assert _cond_match(_item(1, "X", ["vitlöksklyftor"]), {"field": "ingredients", "value": "vitlök"})
    assert _cond_match(_item(1, "X", ["kalkonfärs"]), {"field": "ingredients", "value": "kalkon"})
    assert _cond_match(_item(1, "X", ["gul lök"]), {"field": "ingredients", "value": "lök"})


def test_ingredient_no_false_positives():
    assert not _cond_match(_item(1, "X", ["valnötter"]), {"field": "ingredients", "value": "nöt"})
    assert not _cond_match(_item(1, "X", ["muskatnöt"]), {"field": "ingredients", "value": "nöt"})
    assert not _cond_match(_item(1, "X", ["kebabkött"]), {"field": "ingredients", "value": "nötkött"})
    assert not _cond_match(_item(1, "X", ["vegofärs"]), {"field": "ingredients", "value": "köttfärs"})
    assert not _cond_match(_item(1, "X", ["kyckling"]), {"field": "ingredients", "value": "kalkon"})  # distinct


def test_beef_aliases():
    for ing in ("nötfärs", "entrecôte", "lövbiff", "nötkött", "oxfilé"):
        assert _cond_match(_item(1, "X", [ing]), {"field": "ingredients", "value": "Nötkött"}), ing


def test_category_not_interchangeable_with_ingredient():
    item = _item(1, "Kebabgryta", ["kebabkött"], ["Nötkött"])
    assert not _cond_match(item, {"field": "ingredients", "value": "Nötkött"})
    assert _cond_match(item, {"field": "categories", "value": "Nötkött"})


def test_free_text_does_not_cross_field_leak():
    # plain string = free text over name+categories+ingredients; must_not garlic excludes
    # Pitabröd matches "kebab" only via upstream text search; client must_not keeps it (no garlic)
    raw, _ = _search(must_not=["vitlök"], limit=50)
    assert "Pitabröd grundrecept" in _names(raw)


def test_filter_counts_reported():
    raw, _ = _search(must=[{"field": "ingredients", "value": "kyckling"}], limit=50)
    res = raw["results"]
    assert res["returned_count"] == 11
    assert res["filtered_count"] == 1
    assert res["filter_counts"]["must"] == 1
    assert res["pages_fetched"] >= 1
    assert res["pagination_complete"] is True
