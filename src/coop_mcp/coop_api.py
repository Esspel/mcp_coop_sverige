"""Wrapper around coop-api library's CoopAsyncClient."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import aiohttp
from coop_api import CoopAsyncClient as CoopAsyncClientBase
from coop_api.exceptions import CoopAPIError

from .config import MAX_RETRIES, RETRY_BACKOFF_SECONDS

logger = logging.getLogger(__name__)

# Bounded concurrency for fetching remaining pages once the upstream total
# is known (page 0). Merge order stays ascending-skip, so results are
# identical to sequential fetching regardless of completion order.
_PAGE_CONCURRENCY = 5


def _parse_minutes(value: Any) -> int | None:
    """Parse '30 minuter' / '45 min' / 30 / '1 timme 15 min' to minutes, else None."""
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else None
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().lower()
    hours = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:timme|timmar|tider|h)\b", text)
    minutes = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:minuter|min)\b", text)
    if hours or minutes:
        total = 0.0
        if hours:
            total += float(hours.group(1).replace(",", ".")) * 60
        if minutes:
            total += float(minutes.group(1).replace(",", "."))
        return int(total) if total > 0 else None
    bare = re.search(r"^\s*(\d+(?:[.,]\d+)?)\s*$", text)
    return int(float(bare.group(1).replace(",", "."))) if bare else None


def _to_float(value: Any) -> float | None:
    """Numeric parse accepting Swedish comma decimals and numeric strings."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            return float(value.strip().replace(",", "."))
        except ValueError:
            return None
    return None


def _item_rating(item: dict[str, Any]) -> float | None:
    """Rating where 0/missing votes mean unrated (None), never a low score."""
    raw = _to_float(item.get("averageRating", item.get("average_rating", item.get("rating"))))
    votes = _to_float(item.get("number_of_votes", item.get("numberOfVotes")))
    if votes == 0:
        return None
    if raw is not None and raw > 0:
        return raw
    return None


def _swedish_key(text: str) -> tuple[int, ...]:
    """Swedish collation order: a-z, then å, ä, ö (v and w equivalent)."""
    order = {c: i for i, c in enumerate("abcdefghijklmnopqrstuvwxyz")}
    order.update({"å": 26, "ä": 27, "ö": 28, "w": 21})  # w collates as v
    return tuple(order.get(c, 100 + ord(c)) for c in text)


def _name_sort_key(item: dict[str, Any]) -> tuple[int, tuple[int, ...], str, str]:
    name = _norm_term(str(item.get("name") or ""))
    # Missing names last in BOTH directions: caller pairs this with reverse
    # on the value part only via two-pass sort (see search_recipes).
    return (0 if name else 1, _swedish_key(name), name, str(item.get("id") or ""))


def _item_time_minutes(item: dict[str, Any]) -> int | None:
    for key in ("cooking_time", "cookingTime", "total_time", "totalTime"):
        parsed = _parse_minutes(item.get(key))
        if parsed is not None:
            return parsed
    return None


def _norm_term(text: str) -> str:
    import unicodedata

    return " ".join(unicodedata.normalize("NFC", text).split()).casefold()


# Category->ingredient aliases (explicit, maintainable): a needle naming the
# category also matches these concrete beef ingredients. Never the reverse:
# "kebabkött"/"köttfärs" do not imply beef.
_INGREDIENT_ALIASES: dict[str, frozenset[str]] = {
    "nötkött": frozenset({"nötfärs", "entrecôte", "lövbiff", "oxfilé", "oxstek", "högrev", "ytterfilé", "innerfilé", "biff", "nötkött", "nötstek"}),
    "kyckling": frozenset({"kyckling", "kycklingfilé", "kycklingfiléer", "kycklinglårfilé", "unghöns", "höns", "höna"}),
    "kalkon": frozenset({"kalkon", "kalkonfärs", "kalkonfilé"}),
    "lamm": frozenset({"lamm", "lammfärs", "lammkött", "lammfilé", "lammstek"}),
    "fläsk": frozenset({"fläsk", "fläskkött", "griskött", "fläskfilé", "fläskfärs", "karré", "kotlett"}),
    "köttfärs": frozenset({"köttfärs", "nötfärs", "lammfärs", "fläskfärs", "kalkonfärs"}),
    "vitlök": frozenset({"vitlök", "vitlöksklyfta", "vitlöksklyftor", "vitlökspulver", "vitlöksås", "vitlökssås"}),
    "lök": frozenset({"lök", "gul lök", "röd lök", "rödlök", "gula lökar", "röda lökar", "rödlökar", "schalottenlök", "schalottenlökar", "purjolök", "purjolökar", "salladslök", "salladslökar"}),
    # Generic nut needles expand to the nut family (incl. suffix compounds);
    # specific nuts still match via the prefix/plural rules below.
    "nötter": frozenset(
        {
            "mandel",
            "mandlar",
            "mandelmjöl",
            "kastanj",
            "kastanjer",
            "jordnöt",
            "jordnötter",
            "jordnötssmör",
            "hasselnöt",
            "hasselnötter",
            "valnöt",
            "valnötter",
            "cashewnöt",
            "cashewnötter",
            "pekannöt",
            "pekannötter",
            "pistagenöt",
            "pistagenötter",
            "pinjenöt",
            "pinjenötter",
            "paranöt",
            "paranötter",
        }
    ),
    # Cow's-milk compounds only; plant milks are a denylist in _term_matches.
    "mjölk": frozenset({"mjölk", "filmjölk", "surmjölk", "lättmjölk", "standardmjölk", "minimjölk", "helmjölk", "mjölken"}),
}

_NUT_HEADS = ("jordnöt", "hasselnöt", "valnöt", "cashew", "pekannöt", "pistagenöt", "paranöt", "pinjenöt", "nöt")
_PLANT_MILK_PREFIXES = ("havre", "soja", "kokos", "mandel", "ris", "cashew")
_PLANT_MILKS = frozenset({"havremjölk", "sojamjölk", "kokosmjölk", "mandelmjölk", "rismjölk", "cashewmjölk", "växtdryck", "havredryck", "sojadryck"})
_NOT_NUTS = frozenset({"muskatnöt", "kokosnöt", "muskat"})
_PLURAL_SUFFIXES = ("arna", "erna", "orna", "ar", "er", "or", "en", "et")


def _stem(word: str) -> str:
    for suf in _PLURAL_SUFFIXES:
        if word.endswith(suf) and len(word) - len(suf) >= 3:
            return word[: -len(suf)]
    return word


# Head noun that is not an ingredient by itself: "nöt" must not match
# "valnötter"/"muskatnöt" (nuts/spice) nor "nötfärs" (beef). The other
# head nouns ("kött"/"färs"/"filé") compound-match normally: köttfärs,
# nötfärs, kycklingfilé are exactly what excluding them should catch.
_BARE_NOUNS = {"nöt"}


def _term_matches(needle: str, candidate: str) -> bool:
    """Swedish-aware ingredient/name match: exact, compound-head, or alias.

    Compound heads: "vitlök" matches "vitlöksklyftor", "kyckling" matches
    "kycklingfiléer", "lök" matches "gul lök". Substrings inside a word do
    not match unless the needle is a whole alias/head ("nöt" != "valnötter").
    """
    n = _norm_term(needle)
    c = _norm_term(candidate)
    if not n or not c:
        return False
    if c == n:
        return True
    # False friends first: spice/coconut are not nuts. Check every word and
    # compound forms (kokosnötter, muskatnötspulver) — exact membership leaks.
    # Exempt a needle that itself names the false friend (exclude kokosnöt).
    if n not in _NOT_NUTS and any(w.startswith(x) for w in c.split() for x in _NOT_NUTS if x != n):
        return False
    if n == "nötter" and "kokosnöt" in c.replace(" ", ""):
        return False
    # Plant milks / "mjölkfri" products are not cow's milk (any word).
    if n == "mjölk" and any(w in _PLANT_MILKS or "mjölkf" in w or "mjölkfri" in w for w in c.split()):
        return False
    if n == "mjölk" and (c.startswith(_PLANT_MILK_PREFIXES) and c.endswith("mjölk")):
        return False
    if n in _BARE_NOUNS:
        return n == c
    if c in _INGREDIENT_ALIASES.get(n, frozenset()) or n in _INGREDIENT_ALIASES.get(c, frozenset()):
        return True
    # Nut family: generic nut needle matches candidates built on a nut head
    # (suffix compounds like jordnötter, prefix compounds like nötterkross).
    if n in ("nötter", "mandlar"):
        head = c.replace(" ", "")
        if n == "mandlar":
            if "mandel" in head and "mjölk" not in head:
                return True
        elif any(h in head for h in _NUT_HEADS if h != "nöt") or "nötter" in head:
            # nut compounds only: jordnötter/valnötskross/blandade nötter.
            # NOT nötfärs/nötkött (beef) — the bare "nöt" prefix is meat here.
            # Generic needles return here: prefix/suffix rules below must
            # not re-match false friends (kokosnötter, muskatnöt...).
            return True
        return False
    if n == "mjölk":
        # cow's-milk compounds: mjölk* prefix or *mjölk suffix (filmjölk...),
        # plant milks already excluded above. Derived dairy never matches.
        # Generic needle returns here too: prefix/suffix rules below must
        # not re-match mjölkfri/plant compounds by the back door.
        return "mjölk" in c and not c.startswith(_PLANT_MILK_PREFIXES) and "mjölkf" not in c
    words = c.split()
    if len(words) == 1:
        # plural/inflection symmetry: tomater <-> tomat, kycklingar <-> kycklingfilé
        if _stem(c) == _stem(n) or c.startswith(_stem(n)) and len(c) > len(_stem(n)) and (c[len(_stem(n))].isalpha() or c[len(_stem(n))] in "éè"):
            return True
        # suffix compounds ending in the needle/stem: tomater <-> körsbärstomater
        if c.endswith(n) or c.endswith(_stem(n)):
            return True
        if c.startswith(n) and len(c) > len(n):
            rest = c[len(n) :]
            return rest[0].isalpha() or rest[0] in "éè"
    else:
        if n == words[-1] or n == " ".join(words[-2:]):
            return True
        if n in words:
            return True
        if any(_term_matches(n, w) for w in words):
            return True
    return False


def _item_text(item: dict[str, Any]) -> str:
    parts: list[str] = []
    name = item.get("name")
    if isinstance(name, str):
        parts.append(name)
    categories = item.get("categories") or []
    if isinstance(categories, list):
        for c in categories:
            if isinstance(c, str):
                parts.append(c)
            elif isinstance(c, dict):
                for v in (c.get("value"), c.get("name"), c.get("item")):
                    if isinstance(v, str):
                        parts.append(v)
                        break
    ingredients = item.get("ingredients") or []
    if isinstance(ingredients, list):
        for ing in ingredients:
            if isinstance(ing, str):
                parts.append(ing)
            elif isinstance(ing, dict) and isinstance(ing.get("name"), str):
                parts.append(ing["name"])
    return " ".join(parts).lower()


def _field_values(item: dict[str, Any], field: str | None) -> list[str]:
    if field in (None, "categories", "category"):
        values: list[str] = []
        for c in item.get("categories") or []:
            if isinstance(c, str):
                values.append(c)
            elif isinstance(c, dict):
                for v in (c.get("value"), c.get("name"), c.get("item")):
                    if isinstance(v, str):
                        values.append(v)
                        break
        return values
    if field == "ingredients":
        values = []
        for ing in item.get("ingredients") or []:
            if isinstance(ing, str):
                values.append(ing)
            elif isinstance(ing, dict) and isinstance(ing.get("name"), str):
                values.append(ing["name"])
        return values
    if field == "name":
        name = item.get("name")
        return [name] if isinstance(name, str) and name else []
    return []


def _cond_match(item: dict[str, Any], cond: str | dict[str, Any]) -> bool:
    """Match one {field, value} condition (or plain string) against a search item.

    fields: ingredients | categories (alias category/meal_type/difficulty/
    special_diet) | name | <any> (free text over name+categories+ingredients).
    """
    if isinstance(cond, str):
        field, value = None, cond
    elif isinstance(cond, dict):
        field = cond.get("field") or cond.get("attribute") or cond.get("attributeName")
        value = cond.get("value") or cond.get("values") or cond.get("item") or cond.get("name") or ""
        if isinstance(value, list):
            return any(_cond_match(item, {"field": field, "value": v}) for v in value)
    else:
        return False
    if not isinstance(value, str) or not value.strip():
        return False
    needle = _norm_term(value)
    if field in ("meal_type", "difficulty", "special_diet", "specialDiet"):
        field = "categories"
    if field in ("ingredients", "categories", "category", "name"):
        values = _field_values(item, field)
        # aliases only ever expand an ingredient needle; categories stay exact-ish
        if field == "ingredients":
            return any(_term_matches(value, v) for v in values)
        return any(_norm_term(v) == needle or _term_matches(value, v) for v in values)
    # free text: name + categories + ingredients via the same Swedish-aware
    # matcher (no raw-substring bypass: bare "nöt" must not hit "valnötter").
    values = _field_values(item, "name") + _field_values(item, "categories") + _field_values(item, "ingredients")
    if any(_term_matches(value, v) for v in values):
        return True
    # multi-word phrases only (single words must go through _term_matches,
    # never raw substring — that is what let bare "nöt" hit "valnötter")
    return " " in needle and any(needle in _norm_term(v) for v in values)


def _facet_group_values(data: dict[str, Any], label: str) -> list[str]:
    """Values under one facet group label (real nested tree; legacy fallback)."""
    values: list[str] = []
    seen: set[str] = set()

    def _walk(nodes: Any) -> None:
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            _walk(node.get("categories"))
            name = node.get("item") or node.get("value") or node.get("name")
            if isinstance(name, str) and name and name not in seen:
                seen.add(name)
                values.append(name)

    for facet in (data.get("results") or {}).get("facets") or []:
        if not isinstance(facet, dict):
            continue
        for entry in facet.get("items") or []:
            if isinstance(entry, dict) and (entry.get("item") == label or entry.get("name") == label):
                _walk(entry.get("categories") or [])
        if facet.get("name") == label:
            _walk(facet.get("values") or [])
    return values


def _to_dict(obj: Any) -> dict[str, Any]:
    """Convert an upstream dataclass/dict to a plain dict (never silently {} for models)."""
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        dumped = obj.model_dump()
        return dumped if isinstance(dumped, dict) else {}
    if hasattr(obj, "to_dict"):
        dumped = obj.to_dict()
        return dumped if isinstance(dumped, dict) else {}
    return {}


def _to_dict_or(item: Any) -> dict[str, Any]:
    """_to_dict, falling back to the item itself when it is already a dict-less raw value."""
    result = _to_dict(item)
    if result:
        return result
    return item if isinstance(item, dict) else {}


class CoopAsyncClient:
    """Wrapper providing the interface expected by the MCP service layer.

    Upstream search supports only query + categories server-side, so all
    other recipe filters are applied client-side in search_recipes (they
    cannot see beyond the returned page). The underlying coop-api library
    handles subscription keys internally based on the API endpoint.
    """

    def __init__(self, session: aiohttp.ClientSession | None = None, session_cookie: str = "") -> None:
        """Initialize the wrapper.

        Args:
            session: Optional aiohttp session (will create one if not provided)
            session_cookie: Session cookie for authentication (optional, for member features)
        """
        self._session = session
        self._session_cookie = session_cookie
        self._client: CoopAsyncClientBase | None = None

    async def _ensure_client(self) -> CoopAsyncClientBase:
        """Lazy-initialize the underlying CoopAsyncClient."""
        if self._client is None:
            import aiohttp

            if self._session is None:
                self._session = aiohttp.ClientSession()
            self._client = CoopAsyncClientBase(
                session=self._session,
                session_cookie=self._session_cookie,
            )
        return self._client

    async def close(self) -> None:
        """Close the underlying client and session."""
        if self._client:
            await self._client.close()
            self._client = None
        if self._session:
            await self._session.close()
            self._session = None

    async def __aenter__(self) -> "CoopAsyncClient":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object | None,
    ) -> None:
        await self.close()

    # Recipe search - uses public endpoint (no auth required)
    async def search_recipes(
        self,
        query: str = "",
        limit: int | None = 20,
        ingredients: list[str] | None = None,
        category: str | None = None,
        meal_type: list[str] | None = None,
        difficulty: str | None = None,
        max_time_minutes: int | None = None,
        min_rating: float | None = None,
        special_diet: list[str] | None = None,
        must: list[str | dict[str, Any]] | None = None,
        should: list[str | dict[str, Any]] | None = None,
        must_not: list[str | dict[str, Any]] | None = None,
        sort_by: str | None = None,
        exclude_ids: list[int | str] | None = None,
        sort_direction: str | None = None,
        page_size: int = 100,
        max_pages: int | None = None,
    ) -> dict[str, Any]:
        """Search recipes; fetch ALL upstream pages before client filtering.

        Upstream supports only query/category server-side, so other filters
        run client-side — but over the complete result set (paginated via
        resultsOptions.skip/take, verified live), deduped by id, with no
        page cap unless max_pages is given explicitly.
        count_is_partial/pagination_complete/pagination_error report whether
        coverage was complete; upstream_total is None when upstream omits
        results.count (completeness then unconfirmed, never complete).
        """
        client = await self._ensure_client()
        categories = [category] if category else None

        def clean(g: Any) -> list[Any] | None:
            return [c for c in (g or []) if c is not None] or None

        must, should, must_not = clean(must), clean(should), clean(must_not)

        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        duplicates_removed = 0
        upstream_total: int | None = None
        facets: list[Any] = []
        pages_fetched = 0
        pagination_complete = False
        pagination_error: str | None = None

        async def _page_once(q_skip: int) -> dict[str, Any]:
            """One upstream page attempt. Prefer coop-api's skip/take params if they
            exist; otherwise call the same public endpoint directly (same
            payload/subscription-key handling) with resultsOptions.skip/take.
            """
            try:
                res = await client.search_recipes(query=query, categories=categories, skip=q_skip, take=page_size)  # type: ignore[call-arg]
                raw_res = getattr(res, "raw", res)
                if isinstance(raw_res, dict):
                    return raw_res
            except TypeError:
                # No skip/take support: try the plain call (fakes/older coop-api).
                if hasattr(client, "_api_request_public"):
                    pass  # fall through to the direct paginated request below
                else:
                    res = await client.search_recipes(query=query, categories=categories)
                    raw_res = getattr(res, "raw", res)
                    return raw_res if isinstance(raw_res, dict) else {}
            from coop_api.config import API_V1, RECIPE_SEARCH_URL

            payload: dict[str, Any] = {
                "session": {},
                "user": {"dyid": None, "active_consent_accepted": True, "dyid_server": None},
                "resultsOptions": {"facets": [{"attributeName": "categories", "type": "distinct"}], "skip": q_skip, "take": page_size},
            }
            if query:
                payload["query"] = query
            if categories:
                payload["filters"] = [{"attributeName": "categories", "values": categories}]
            data = await client._api_request_public("POST", f"{RECIPE_SEARCH_URL}?api-version={API_V1}", json=payload)  # noqa: SLF001
            return data if isinstance(data, dict) else {}

        # Retryable: transient transport/timeout errors and upstream API errors.
        _RETRYABLE = (aiohttp.ClientError, TimeoutError, CoopAPIError)

        async def _page(q_skip: int) -> dict[str, Any]:
            """One upstream page with bounded retries (exponential backoff)."""
            last_exc: Exception | None = None
            for attempt in range(MAX_RETRIES + 1):
                try:
                    return await _page_once(q_skip)
                except _RETRYABLE as exc:
                    last_exc = exc
                    if attempt < MAX_RETRIES:
                        await asyncio.sleep(RETRY_BACKOFF_SECONDS * (2**attempt))
            assert last_exc is not None  # loop only exits via return or exhausted retries
            raise last_exc

        def _merge(page_items: list[Any]) -> int:
            """Dedupe-merge one page into items (ascending-skip order). Returns fresh count."""
            nonlocal duplicates_removed
            fresh = 0
            for it in page_items:
                if not isinstance(it, dict):
                    continue
                key = str(it.get("id")) if it.get("id") is not None else None
                if key is not None and key in seen:
                    duplicates_removed += 1
                    continue
                if key is not None:
                    seen.add(key)
                items.append(it)
                fresh += 1
            return fresh

        def _err(exc: Exception) -> str:
            return f"{type(exc).__name__}: {str(exc)[:200]}"

        # Page 0 first: it carries results.count (the upstream total) and
        # facets. Failure here (after retries) is an error, not an empty result.
        try:
            raw0 = await _page(0)
        except Exception as exc:
            raise CoopAPIError(f"recipe search failed: {_err(exc)}") from exc
        if not isinstance(raw0, dict):
            raw0 = {}
        res0 = raw0.get("results") or {}
        count0 = res0.get("count")
        if isinstance(count0, int) and count0 >= 0:
            upstream_total = count0
        facets = res0.get("facets") or []
        first_items = res0.get("items") or []
        pages_fetched += 1
        _merge(first_items)

        if upstream_total is not None:
            # Known total: fetch remaining offsets with bounded concurrency,
            # merge in ascending-skip order (deterministic dedupe/order).
            offsets = list(range(len(first_items) if first_items else page_size, upstream_total, page_size)) if upstream_total > 0 else []
            if max_pages is not None:
                offsets = offsets[: max(0, max_pages - 1)]
            empty_short = False
            if offsets:
                sem = asyncio.Semaphore(_PAGE_CONCURRENCY)

                async def _fetch(off: int) -> tuple[int, Any]:
                    async with sem:
                        try:
                            return off, await _page(off)
                        except Exception as exc:  # recorded below; other pages kept
                            return off, exc

                fetched = await asyncio.gather(*(_fetch(o) for o in offsets))
                fetched.sort(key=lambda pair: pair[0])
                for off, page in fetched:
                    if isinstance(page, Exception):
                        pagination_error = _err(page)
                        continue
                    pages_fetched += 1
                    page_items = (page.get("results") or {}).get("items") or [] if isinstance(page, dict) else []
                    if not page_items:
                        empty_short = True
                        continue
                    if _merge(page_items) == 0 and len(items) < upstream_total:
                        # Upstream repeated an earlier page (e.g. ignores
                        # skip/take): coverage short of results.count is
                        # unconfirmed, never complete.
                        empty_short = True
                if pagination_error is None and empty_short and len(items) < upstream_total:
                    pagination_error = "upstream page returned no items before results.count was reached"
            # Complete iff every offset up to the total was fetched without
            # error or short page, and an explicit page cap did not cut us short.
            total_pages = (upstream_total + page_size - 1) // page_size if upstream_total else 0
            pagination_complete = pagination_error is None and not empty_short and pages_fetched >= total_pages and (max_pages is None or pages_fetched >= min(max_pages, total_pages))
            if upstream_total == 0:
                pagination_complete = pagination_error is None and not first_items
        else:
            # Unknown total: sequential until an empty/all-duplicate page.
            skip = len(first_items) if first_items else page_size
            while max_pages is None or pages_fetched < max_pages:
                try:
                    page = await _page(skip)
                except Exception as exc:  # partial failure: keep what we have, report it
                    pagination_error = _err(exc)
                    break
                if not isinstance(page, dict):
                    break
                page_items = (page.get("results") or {}).get("items") or []
                pages_fetched += 1
                fresh = _merge(page_items)
                skip += len(page_items) if page_items else page_size
                if not page_items or fresh == 0:
                    break
            pagination_complete = False  # total unknown: completeness unconfirmed, never complete
            pagination_error = pagination_error or "upstream did not report results.count; completeness unconfirmed"

        returned_count = len(items)
        _has_filter = bool(ingredients or meal_type or difficulty or special_diet or must or should or must_not or exclude_ids or max_time_minutes is not None or min_rating is not None)
        filter_counts: dict[str, int] = {}

        def _apply(name: str, group: Any, pred: Any) -> None:
            nonlocal items
            if name in ("must", "should", "must_not"):
                conds = clean(group)
                if not conds:
                    return
                before = items
                if name == "must":
                    items = [it for it in items if all(_cond_match(it, c) for c in conds)]
                elif name == "should":
                    items = [it for it in items if any(_cond_match(it, c) for c in conds)]
                else:
                    items = [it for it in items if not any(_cond_match(it, c) for c in conds)]
                filter_counts[name] = len(items)
                logger.info("search filter %s: %d -> %d", name, len(before), len(items))
                return
            before = items
            items = [it for it in items if pred(it)]
            filter_counts[name] = len(items)
            logger.info("search filter %s: %d -> %d", name, len(before), len(items))

        if ingredients:
            _apply("ingredients", ingredients, lambda it: any(_cond_match(it, {"field": "ingredients", "value": ing}) for ing in ingredients))
        if meal_type:
            _apply("meal_type", meal_type, lambda it: any(_cond_match(it, {"field": "categories", "value": mt}) for mt in meal_type))
        if difficulty:
            _apply("difficulty", difficulty, lambda it: _cond_match(it, {"field": "categories", "value": difficulty}))
        if special_diet:
            _apply("special_diet", special_diet, lambda it: any(_cond_match(it, {"field": "categories", "value": sd}) for sd in special_diet))
        if max_time_minutes is not None:
            _apply("max_time_minutes", None, lambda it: (t := _item_time_minutes(it)) is not None and t <= max_time_minutes)
        if min_rating is not None:
            _apply("min_rating", None, lambda it: (r := _item_rating(it)) is not None and r >= min_rating)
        _apply("must", must, None)
        _apply("should", should, None)

        # must_not diagnostics: capture ingredient-field matches before removal
        # so clients see WHY recipes were excluded (ICA leaves them in results;
        # Coop removes them AND reports them). Capped at 50 entries.
        exclusion_matches: list[dict[str, Any]] = []
        excluded_count = 0
        recipes_without_ingredient_data = 0
        must_not_conds = clean(must_not) or []
        if must_not_conds:
            ing_terms: list[str] = []
            for cond in must_not_conds:
                _f = cond.get("field") or cond.get("attribute") or cond.get("attributeName") if isinstance(cond, dict) else None
                if _f == "ingredients":
                    _v = cond.get("value") or cond.get("values") or cond.get("item") or cond.get("name")
                    ing_terms.extend(_v if isinstance(_v, list) else ([_v] if isinstance(_v, str) else []))
            for it in items:
                ing_names = _field_values(it, "ingredients")
                if ing_terms and not ing_names:
                    recipes_without_ingredient_data += 1
                matched_terms = [t for t in ing_terms if any(_term_matches(t, v) for v in ing_names)]
                if matched_terms:
                    excluded_count += 1
                    matched_ings = sorted({v for t in matched_terms for v in ing_names if _term_matches(t, v)})
                    if len(exclusion_matches) < 50:
                        exclusion_matches.append({"recipe_id": it.get("id"), "name": it.get("name"), "matched_terms": matched_terms, "matched_ingredients": matched_ings})
        _apply("must_not", must_not, None)
        if exclude_ids:
            excluded = {str(i) for i in exclude_ids}
            _apply("exclude_ids", exclude_ids, lambda it: str(it.get("id")) not in excluded)

        if sort_by not in (None, "rating", "cooking_time", "time", "name", "relevance"):
            raise ValueError(f"Unknown sort_by: {sort_by!r} (expected rating|cooking_time|time|name|relevance)")
        if sort_direction not in (None, "asc", "desc"):
            raise ValueError(f"Unknown sort_direction: {sort_direction!r} (expected asc|desc)")
        active_field = None if sort_by in (None, "relevance") else ("cooking_time" if sort_by == "time" else sort_by)
        _default_dir = {"rating": "desc", "cooking_time": "asc", "name": "asc"}.get(active_field or "", "asc")
        active_direction = sort_direction or _default_dir

        def _value_desc(lst: list[dict[str, Any]], value_fn: Any) -> None:
            # Two-pass: tiebreak (name, id) ascending first, then value.
            # Python's sort is stable, so `reverse` flips only the value
            # pass — equal values keep deterministic name/id order.
            lst.sort(key=lambda it: (_swedish_key(_norm_term(str(it.get("name") or ""))), str(it.get("id") or "")))
            lst.sort(key=lambda it: value_fn(it) or 0, reverse=(active_direction == "desc"))

        if active_field == "rating":
            rated = [it for it in items if _item_rating(it) is not None]
            unrated = [it for it in items if _item_rating(it) is None]
            _value_desc(rated, _item_rating)
            items = rated + unrated
        elif active_field == "cooking_time":
            known = [it for it in items if _item_time_minutes(it) is not None]
            unknown = [it for it in items if _item_time_minutes(it) is None]
            _value_desc(known, _item_time_minutes)
            items = known + unknown
        elif active_field == "name":
            named = [it for it in items if str(it.get("name") or "").strip()]
            unnamed = [it for it in items if not str(it.get("name") or "").strip()]
            named.sort(key=lambda it: str(it.get("id") or ""))
            named.sort(key=lambda it: _swedish_key(_norm_term(str(it.get("name") or ""))), reverse=(active_direction == "desc"))
            items = named + unnamed
        active_sort = {"field": active_field or "relevance", "direction": active_direction if active_field else None}

        filtered_count = len(items)
        if limit is None:
            limit = 20
        if limit:
            items = items[:limit]

        logger.info(
            "search_recipes done: pages=%d retrieved=%d duplicates=%d filtered=%d returned=%d upstream_total=%s complete=%s",
            pages_fetched,
            returned_count,
            duplicates_removed,
            filtered_count,
            len(items),
            upstream_total,
            pagination_complete,
        )
        return {
            "results": {
                "count": upstream_total,
                "items": items,
                "facets": facets,
                "upstream_total": upstream_total,
                "returned_count": returned_count,
                "filtered_count": filtered_count,
                "count_is_partial": bool(not pagination_complete or (_has_filter and upstream_total is not None and upstream_total > returned_count) or upstream_total is None),
                "pages_fetched": pages_fetched,
                "duplicates_removed": duplicates_removed,
                "filter_counts": filter_counts,
                "pagination_complete": pagination_complete,
                "pagination_error": pagination_error,
                "active_sort": active_sort,
                "active_filters": {
                    "ingredients": ingredients,
                    "meal_type": meal_type,
                    "difficulty": difficulty,
                    "special_diet": special_diet,
                    "max_time_minutes": max_time_minutes,
                    "min_rating": min_rating,
                    "must": must,
                    "should": should,
                    "must_not": must_not,
                    "exclude_ids": exclude_ids,
                    "category": category,
                    "query": query,
                },
                "exclusion_matches": exclusion_matches,
                "excluded_count": excluded_count,
                "exclusion_truncated": excluded_count > len(exclusion_matches),
                "excluded_terms_still_present": (sorted({t for t in ing_terms if any(_cond_match(it, {"field": "ingredients", "value": t}) for it in items)}) if must_not_conds else []),
                "recipes_without_ingredient_data": recipes_without_ingredient_data,
            }
        }

    # Global search - uses public endpoint
    async def global_search(
        self,
        query: str = "",
        store: str = "253000",
        results_take: int = 4,
        stores_take: int = 4,
        editorial_take: int = 4,
        pointshop_take: int = 6,
        recipes_take: int = 5,
        recipes_is_food_box: bool = False,
    ) -> dict[str, Any]:
        """Global search across products, recipes, and articles using public endpoint."""
        client = await self._ensure_client()
        result = await client.global_search(
            query=query,
            store=store,
            results_take=results_take,
            stores_take=stores_take,
            editorial_take=editorial_take,
            pointshop_take=pointshop_take,
            recipes_take=recipes_take,
            recipes_is_food_box=recipes_is_food_box,
        )
        return result.raw if hasattr(result, "raw") else {}

    # Recipe detail - uses public endpoint (no auth required)
    async def get_recipe_by_id(self, recipe_id: int | str) -> dict[str, Any]:
        """Get recipe by ID using public endpoint."""
        client = await self._ensure_client()
        result = await client.get_recipe_by_id(recipe_id)
        if hasattr(result, "to_dict"):
            return result.to_dict()
        return _to_dict(result)

    async def get_recipes_by_external_ids(self, external_ids: list[int | str]) -> list[dict[str, Any]]:
        """Get multiple recipes by external IDs.

        shortcut: upstream joins IDs as ``recipeIds=a,b`` which Coop rejects
        with 400 ("The value 'a,b' is not valid"), so fetch individually and
        let callers keep successes when one ID fails.
        """
        client = await self._ensure_client()
        results: list[dict[str, Any]] = []
        errors: list[str] = []
        for external_id in external_ids:
            try:
                detail = _to_dict(await client.get_recipe_by_id(external_id))
            except CoopAPIError as exc:
                logger.warning("get_recipe_by_id(%s) failed: %s", str(external_id).replace(chr(13), " ").replace(chr(10), " ")[:50], str(exc).replace(chr(13), " ").replace(chr(10), " ")[:200])
                errors.append(f"{str(external_id)[:50]}: {str(exc)[:200]}")
                continue
            if detail:
                # Surface external id so service doesn't confuse internal/external.
                detail.setdefault("external_id", external_id)
                results.append(detail)
        if errors and not results:
            raise CoopAPIError("; ".join(errors))
        return results

    # Category and filter metadata - uses public endpoint
    @staticmethod
    def _facet_names(raw: Any, facet_names: tuple[str, ...]) -> list[str]:
        """Extract names from real facets: {name, items:[{item, categories:[{item}]}]}.

        Also accepts legacy {name, values:[{value|name}]} so unit fixtures and
        upstream changes don't silently yield []. Unknown facets (only
        "categories" is actually returned by search) are logged, not hidden.
        """
        if not isinstance(raw, dict):
            raise CoopAPIError(f"Could not interpret recipe search response for facets: {type(raw).__name__}")
        facets = raw.get("results", {}).get("facets") or []
        names: list[str] = []
        seen: set[str] = set()

        def _add(name: Any) -> None:
            if isinstance(name, str) and name and name not in seen:
                seen.add(name)
                names.append(name)

        def _walk(nodes: Any) -> None:
            for node in nodes or []:
                if not isinstance(node, dict):
                    continue
                _add(node.get("item") or node.get("value") or node.get("name"))
                _walk(node.get("categories"))

        for facet in facets:
            if not isinstance(facet, dict):
                continue
            facet_name = facet.get("name") or facet.get("attributeName") or ""
            if facet_name not in facet_names:
                logger.debug("Ignoring unexpected facet %r", facet_name)
                continue
            _walk(facet.get("items") or facet.get("values") or [])
        return names

    async def get_all_categories(self) -> list[str]:
        """Get all category values, excluding facet group labels (Typ av rätt, ...).

        The old _facet_names walk added both labels and values to one flat
        list; _facet_groups keeps them apart, so flatten its values only.
        """
        client = await self._ensure_client()
        result = await client.search_recipes(query="")
        names: list[str] = []
        seen: set[str] = set()
        for values in self._facet_groups(getattr(result, "raw", result)).values():
            for name in values:
                if name not in seen:
                    seen.add(name)
                    names.append(name)
        return names

    @staticmethod
    def _facet_groups(raw: Any) -> dict[str, list[str]]:
        """Group facet values by their top-level label (Typ av rätt, Måltid, …).

        Real shape: results.facets[0].items = [{item: "Typ av rätt",
        categories: [{item, categories:[...]}]}, ...]. Empty groups omitted.
        """
        groups: dict[str, list[str]] = {}
        if not isinstance(raw, dict):
            return groups
        for facet in (raw.get("results") or {}).get("facets") or []:
            if not isinstance(facet, dict):
                continue
            for entry in facet.get("items") or []:
                if not isinstance(entry, dict):
                    continue
                label = entry.get("item") or entry.get("name") or ""
                values: list[str] = []
                seen: set[str] = set()

                def _walk(nodes: Any) -> None:
                    for node in nodes or []:
                        if not isinstance(node, dict):
                            continue
                        _walk(node.get("categories"))
                        name = node.get("item") or node.get("value") or node.get("name")
                        if isinstance(name, str) and name and name not in seen:
                            seen.add(name)
                            values.append(name)

                _walk(entry.get("categories") or [])
                if label and values:
                    groups.setdefault(str(label), []).extend(values)
            # Legacy {name, values:[...]} facets only. The real shape has
            # {name: "categories", items: [...]} where top-level items are
            # group LABELS ("Typ av rätt", ...) — walking those into a
            # "categories" group leaked the labels into category lists.
            legacy_name = facet.get("name")
            if legacy_name and facet.get("values") and not facet.get("items"):
                legacy_values = CoopAsyncClient._facet_names(raw, (str(legacy_name),))
                if legacy_values:
                    groups.setdefault(str(legacy_name), []).extend(legacy_values)
        return groups

    async def get_filter_metadata(self) -> dict[str, list[str]]:
        """Get filter metadata: grouped facet values plus legacy aliases
        (categories/meal_types/difficulties/special_diets)."""
        client = await self._ensure_client()
        result = await client.search_recipes(query="")
        raw = getattr(result, "raw", result)
        groups = self._facet_groups(raw)
        aliases = {"categories": "Typ av rätt", "meal_types": "Måltid", "difficulties": "Svårighetsgrad", "special_diets": "Specialkost"}
        for alias, source in aliases.items():
            if source in groups:
                groups[alias] = groups[source]
        if "Vegetariskt/veganskt" in groups:
            merged = list(groups.get("special_diets", []))
            merged.extend(v for v in groups["Vegetariskt/veganskt"] if v not in merged)
            groups["special_diets"] = merged
            groups.setdefault("special_diet", merged)
        legacy_sources = {"categories": ("categories", "category"), "meal_types": ("meal_type", "mealTypes"), "difficulties": ("difficulty", "difficulties"), "special_diets": ("special_diet", "specialDiets")}
        for key, names in legacy_sources.items():
            if key not in groups or not groups[key]:
                groups[key] = self._facet_names(raw, names)
        return groups

    # ------------------------------------------------------------------
    # Static helpers for filter metadata extraction (delegate to _facet_names)
    # ------------------------------------------------------------------

    @staticmethod
    def _extract(data: dict[str, Any], *facet_names: str) -> list[str]:
        return CoopAsyncClient._facet_names(data, facet_names)

    @staticmethod
    def extract_categories(data: dict[str, Any]) -> list[str]:
        """Extract unique category names (real: facets[].items[].item, recursive)."""
        return CoopAsyncClient._extract(data, "categories", "category")

    @staticmethod
    def extract_meal_types(data: dict[str, Any]) -> list[str]:
        return CoopAsyncClient._extract(data, "meal_type", "mealTypes")

    @staticmethod
    def extract_difficulties(data: dict[str, Any]) -> list[str]:
        return CoopAsyncClient._extract(data, "difficulty", "difficulties")

    @staticmethod
    def extract_special_diets(data: dict[str, Any]) -> list[str]:
        """Values under Specialkost + Vegetariskt/veganskt (legacy: special_diet)."""
        values = _facet_group_values(data, "Specialkost") + _facet_group_values(data, "Vegetariskt/veganskt") + CoopAsyncClient._extract(data, "special_diet", "specialDiets")
        seen: set[str] = set()
        unique: list[str] = []
        for value in values:
            if value not in seen:
                seen.add(value)
                unique.append(value)
        return unique

    # Store lookup - uses public endpoint
    async def get_stores_by_coordinates(self, latitude: float, longitude: float, *, limit: int | None = None) -> list[dict[str, Any]]:
        """Get stores by coordinates using public endpoint."""
        client = await self._ensure_client()
        result = await client.get_stores_by_coordinates(latitude, longitude, limit=limit)
        if isinstance(result, list):
            return [_to_dict_or(item) for item in result]
        return []

    async def get_store_info(self, ledger_account_number: str | int, *, include_flyers: bool = False) -> dict[str, Any]:
        """Get store info using public endpoint. Requires 6-digit ledgerAccountNumber."""
        ledger = str(ledger_account_number).strip()
        if not (ledger.isdigit() and len(ledger) == 6):
            raise CoopAPIError(f"ledgerAccountNumber must be six digits, got {ledger_account_number!r}")
        client = await self._ensure_client()
        return _to_dict(await client.get_store_info(ledger, include_flyers=include_flyers))

    async def get_sorting_groups(self, store_ledger_account_number: str | int) -> list[dict[str, Any]]:
        """Get sorting groups for a store. Requires 6-digit ledger account number."""
        ledger = str(store_ledger_account_number).strip()
        if not (ledger.isdigit() and len(ledger) == 6):
            raise CoopAPIError(f"store ledger account number must be six digits, got {store_ledger_account_number!r}")
        client = await self._ensure_client()
        result = await client.get_sorting_groups(ledger)
        if isinstance(result, list):
            return [_to_dict(r) or r for r in result]
        if isinstance(result, dict):
            groups = result.get("sortingGroups") or result.get("groups") or result.get("items") or []
            return [g if isinstance(g, dict) else _to_dict(g) for g in groups]
        return []

    # Loyalty/Bonus - requires authentication
    async def get_loyalty_balance(self) -> dict[str, Any]:
        """Get loyalty points balance (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_loyalty_balance()
        return _to_dict(result)

    async def get_loyalty_summary_yearly(self) -> dict[str, Any]:
        """Get yearly loyalty summary (requires session cookie). Upstream has no year param."""
        client = await self._ensure_client()
        return _to_dict(await client.get_loyalty_summary_yearly())

    async def get_loyalty_bonus_levels(self) -> dict[str, Any]:
        """Get bonus-progress levels (requires session cookie). Upstream returns a
        bonus ladder (levels + progress), not a transaction timeline."""
        client = await self._ensure_client()
        result = await client.get_loyalty_timeline()
        if hasattr(result, "model_dump"):
            return result.model_dump()
        return {}

    # Shopping list - requires authentication
    async def get_shopping_lists(self) -> list[dict[str, Any]]:
        """Get shopping lists (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_shopping_lists()
        if isinstance(result, list):
            return [_to_dict_or(item) for item in result]
        return []

    async def create_shopping_list(self, name: str) -> dict[str, Any]:
        """Create shopping list (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.create_shopping_list(name)
        return _to_dict(result)

    async def delete_shopping_list(self, shopping_list_id: str | int) -> dict[str, Any]:
        """Delete shopping list (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.delete_shopping_list(shopping_list_id)
        return _to_dict(result)

    async def add_item_to_shopping_list(
        self,
        shopping_list_id: str | int,
        name: str,
        quantity: str | float | None = None,
        unit: str | None = None,
        placement: str | None = None,
    ) -> Any:
        """Add item to shopping list (requires session cookie)."""
        client = await self._ensure_client()
        return await client.add_item_to_shopping_list(
            shopping_list_id=shopping_list_id,
            name=name,
            quantity=quantity,
            unit=unit,
            placement=placement,
        )

    async def update_item_in_shopping_list(
        self,
        shopping_list_id: str | int,
        product_id: str | int,
        name: str | None = None,
        quantity: str | float | None = None,
        unit: str | None = None,
        placement: str | None = None,
        is_checked: bool | None = None,
        external_ingredient_id: str | int | None = None,
    ) -> Any:
        """Update shopping list item (requires session cookie)."""
        client = await self._ensure_client()
        return await client.update_item_in_shopping_list(
            shopping_list_id=shopping_list_id,
            product_id=product_id,
            name=name,
            quantity=quantity,
            unit=unit,
            placement=placement,
            is_checked=is_checked,
            external_ingredient_id=external_ingredient_id,
        )

    async def delete_item_from_shopping_list(self, shopping_list_id: str | int, product_id: str | int | list[str | int]) -> Any:
        """Delete shopping list item (requires session cookie)."""
        client = await self._ensure_client()
        return await client.delete_item_from_shopping_list(
            shopping_list_id=shopping_list_id,
            product_id=product_id,
        )

    async def execute_shopping_list_actions(self, actions: list[dict[str, Any]]) -> Any:
        """Execute action batch on shopping lists (requires session cookie)."""
        client = await self._ensure_client()
        return await client.execute_shopping_list_actions(actions)

    # Personal offers - requires authentication
    async def get_personal_offers(self, store_ledger: str | int | None = None) -> list[dict[str, Any]]:
        """Get personal offers (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_personal_offers(store_ledger=store_ledger)
        if isinstance(result, list):
            return [_to_dict_or(item) for item in result]
        return []

    async def activate_offer(self, identifier: str) -> dict[str, Any]:
        """Activate an offer (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.activate_offer(identifier)
        return _to_dict(result)

    async def add_offer_to_shopping_list(
        self,
        shopping_list_id: str | int,
        offer: Any,
    ) -> Any:
        """Add an offer to a shopping list via the offer endpoint (REST)."""
        if isinstance(offer, dict):
            from coop_api.models.offers import Deal, PersonalOffer

            # model_dump() shape: identifier/title/offer_data at top level —
            # PersonalOffer.from_dict handles it, but campaign ids must go
            # via Deal so the library sends DKE:<campaign_id>. Dicts already
            # carrying offer_type (e.g. from get_store_offers) route likewise.
            if offer.get("offer_type") == "DKE" or offer.get("offerType") == "DKE" or offer.get("campaign_id") or offer.get("campaignId"):
                offer = Deal.from_dict({**offer, "campaignId": offer.get("campaign_id") or offer.get("campaignId") or offer.get("id")})
            elif offer.get("offer_data") is not None or offer.get("identifier") or offer.get("offer"):
                offer = PersonalOffer.from_dict(offer)
            else:
                offer = PersonalOffer.from_dict(offer)
        client = await self._ensure_client()
        return await client.add_offer_to_shopping_list(shopping_list_id, offer)

    # Store offers - non-personal campaigns/deals for a store (sorting-groups endpoint)
    async def get_store_offers(self, ledger_account_number: str | int) -> list[dict[str, Any]]:
        """Get non-personal store offers. ``ledger_account_number`` must be six digits.

        The upstream ``/dke/offers/sorting-groups/{ledger}`` payload is a list
        of sorting groups, each with ``campaigns`` (deals/offers). Returned
        verbatim (list of group dicts); the service layer structures it.
        """
        ledger = str(ledger_account_number).strip()
        if not (ledger.isdigit() and len(ledger) == 6):
            raise CoopAPIError(f"store ledger account number must be six digits, got {ledger_account_number!r}")
        client = await self._ensure_client()
        result = await client.get_sorting_groups(ledger)
        if isinstance(result, list):
            return [item if isinstance(item, dict) else _to_dict(item) or item for item in result]
        if isinstance(result, dict):
            groups = result.get("sortingGroups") or result.get("groups") or result.get("items") or []
            return [g if isinstance(g, dict) else _to_dict(g) or g for g in groups]
        return []

    # Purchase history - requires authentication
    async def get_purchase_history(self, year: int, month: int) -> list[dict[str, Any]]:
        """Get purchase history (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_purchase_history(year=year, month=month)
        # PurchaseHistory has entries which are PurchaseHistoryEntry objects
        if hasattr(result, "entries"):
            return [entry.raw for entry in result.entries]
        return []

    # Favorite stores - requires authentication
    async def get_favorite_stores(self) -> list[dict[str, Any]]:
        """Get favorite stores (requires session cookie)."""
        client = await self._ensure_client()
        result = await client.get_favorite_stores()
        if isinstance(result, list):
            return [_to_dict_or(item) for item in result]
        return []

    # --- Extended loyalty / account (requires session cookie) ---

    async def get_household(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_household())

    async def get_associations(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_associations())

    async def get_eligible_for_points(self) -> bool:
        client = await self._ensure_client()
        return bool(await client.get_eligible_for_points())

    async def get_points_matrix(self, levels: int = 5) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_points_matrix(levels=levels))

    async def get_expiring_points(self, year: int) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.get_expiring_points(year)
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def get_monthly_earnings(self, year: int, month: int) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_monthly_earnings(year, month))

    async def get_previous_summary(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_previous_summary())

    async def get_timeline_summary(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_timeline_summary())

    async def get_consumption(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_consumption())

    async def get_consumption_peer(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_consumption_peer())

    async def get_health_summary(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_health_summary())

    async def get_voucher_details(self, code: str) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_voucher_details(code))

    async def get_point_transactions(self, *, from_date: str | None = None, to_date: str | None = None, year: int | None = None, month: int | None = None, page: int = 0, size: int = 5) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.get_point_transactions(from_date=from_date, to_date=to_date, year=year, month=month, page=page, size=size)
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def get_point_withdrawals(self, *, from_date: str | None = None, to_date: str | None = None, year: int | None = None, month: int | None = None, page: int = 0, size: int = 5) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.get_point_withdrawals(from_date=from_date, to_date=to_date, year=year, month=month, page=page, size=size)
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def get_bonus_transactions(self, *, from_date: str | None = None, to_date: str | None = None, year: int | None = None, month: int | None = None, page: int = 0, size: int = 5) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_bonus_transactions(from_date=from_date, to_date=to_date, year=year, month=month, page=page, size=size))

    async def purchase_offer(self, offer_id: str | int, payload: dict[str, Any] | None = None) -> Any:
        client = await self._ensure_client()
        return await client.purchase_offer(offer_id, payload)

    async def add_household_member(self, social_security_number: str) -> Any:
        client = await self._ensure_client()
        return await client.add_household_member(social_security_number)

    async def get_connected_cards(self) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.get_connected_cards()
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def add_connected_card(self, payload: dict[str, Any]) -> Any:
        client = await self._ensure_client()
        return await client.add_connected_card(payload)

    async def delete_connected_card(self, card_id: str | int) -> Any:
        client = await self._ensure_client()
        return await client.delete_connected_card(card_id)

    # --- Extended stores (public unless noted) ---

    async def get_stores_by_ids(self, store_ids: list[str | int]) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.get_stores_by_ids(store_ids)
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def add_favorite_store(self, ledger_id: str | int) -> Any:
        ledger = str(ledger_id).strip()
        if not (ledger.isdigit() and len(ledger) == 6):
            raise CoopAPIError(f"store ledger account number must be six digits, got {ledger_id!r}")
        client = await self._ensure_client()
        return await client.add_favorite_store(ledger)

    async def remove_favorite_store(self, ledger_id: str | int) -> Any:
        ledger = str(ledger_id).strip()
        if not (ledger.isdigit() and len(ledger) == 6):
            raise CoopAPIError(f"store ledger account number must be six digits, got {ledger_id!r}")
        client = await self._ensure_client()
        return await client.remove_favorite_store(ledger)

    async def get_store_sub_pages(self, ledger_id: str | int) -> list[dict[str, Any]]:
        ledger = str(ledger_id).strip()
        if not (ledger.isdigit() and len(ledger) == 6):
            raise CoopAPIError(f"store ledger account number must be six digits, got {ledger_id!r}")
        client = await self._ensure_client()
        result = await client.get_store_sub_pages(ledger)
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def get_store_campaign_page(self, name: str) -> dict[str, Any] | None:
        client = await self._ensure_client()
        result = await client.get_store_campaign_page(name)
        return _to_dict(result) if result is not None else None

    # --- Profile (requires session cookie) ---

    async def get_profile(self) -> dict[str, Any] | None:
        client = await self._ensure_client()
        result = await client.get_profile()
        return _to_dict(result) if result is not None else None

    async def create_default_profile(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.create_default_profile())

    async def update_profile(self, payload: dict[str, Any]) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.update_profile(payload))

    async def get_favorite_products(self) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.get_favorite_products()
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def add_favorite_product(self, product_id: str | int) -> Any:
        client = await self._ensure_client()
        return await client.add_favorite_product(product_id)

    async def remove_favorite_product(self, product_id: str | int) -> Any:
        client = await self._ensure_client()
        return await client.remove_favorite_product(product_id)

    async def get_current_user(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_current_user())

    async def get_customer_data(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_customer_data())

    # --- Smart shopping lists (requires session cookie) ---

    async def get_smart_shopping_lists(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_smart_shopping_lists())

    async def get_smart_shopping_list(self, list_id: str | int) -> Any:
        client = await self._ensure_client()
        result = await client.get_smart_shopping_list(list_id)
        return _to_dict(result) if hasattr(result, "model_dump") or hasattr(result, "to_dict") else result

    async def get_suggested_list(self) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_suggested_list())

    async def save_suggested_list(self, name: str, products: list[dict[str, Any]]) -> Any:
        client = await self._ensure_client()
        return await client.save_suggested_list(name, products)

    async def search_ingredients(self, name: str) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.search_ingredients(name)
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def get_grouped_recommendations(self, amount: int = 150) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_grouped_recommendations(amount=amount))

    async def rename_smart_shopping_list(self, list_id: str | int, name: str) -> Any:
        client = await self._ensure_client()
        return await client.rename_smart_shopping_list(list_id, name)

    async def add_recipe_to_smart_list(self, list_id: str | int, recipe_id: str | int, ingredients: Any = None) -> Any:
        client = await self._ensure_client()
        return await client.add_recipe_to_smart_list(list_id, recipe_id, ingredients)

    async def add_recipe_to_shopping_list(self, shopping_list_id: str | int, recipe_id: str | int, ingredients: Any = None) -> Any:
        client = await self._ensure_client()
        return await client.add_recipe_to_shopping_list(shopping_list_id, recipe_id, ingredients)

    async def remove_recipe_from_smart_list(self, list_id: str | int, recipe_id: str | int) -> Any:
        client = await self._ensure_client()
        return await client.remove_recipe_from_smart_list(list_id, recipe_id)

    # --- Personalization search (public) ---

    async def search_products(self, query: str, *, store_id: str | int | None = None, page: int = 0, take: int = 20, quick_search: bool = False) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.search_products_loop(query, store_id=store_id, page=page, take=take, quick_search=quick_search))

    async def search_stores_query(self, query: str, *, take: int = 4) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.search_stores_loop(query, take=take))

    async def search_entities(self, query: str, *, store_id: str | int | None = None, take: int = 20, page: int = 0) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.search_entities(query, store_id=store_id, take=take, page=page))

    async def search_entities_by_attribute(self, body: dict[str, Any], *, store_id: str | int | None = None) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.search_entities_by_attribute(body, store_id=store_id))

    async def search_entities_by_id(self, ids: list[str | int], *, store_id: str | int | None = None) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.search_entities_by_id(ids, store_id=store_id)
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def search_pointshop_by_id(self, ids: list[str | int], *, store_id: str | int | None = None) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        try:
            result = await client.search_pointshop_by_id(ids, store_id=store_id)
        except TypeError:
            result = await client.search_pointshop_by_id(ids)
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def search_pointshop(self, query: str = "", *, take: int = 20, page: int = 0) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.search_pointshop(query, take=take, page=page))

    async def autocomplete(self, query: str, *, take: int = 5) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.autocomplete(query, take=take))

    async def get_related_products(self, product_id: str | int, *, take: int = 10, store_id: str | int | None = None) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_related_products(product_id, take=take, store_id=store_id))

    async def get_related_products_multiple(self, product_ids: list[str | int], *, take: int = 10, store_id: str | int | None = None) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_related_products_multiple(product_ids, take=take, store_id=store_id))

    async def get_product_promotions(self, body: dict[str, Any], *, store_id: str | int | None = None) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_product_promotions(body, store_id=store_id))

    async def get_popular_recommendations(self, *, store_id: str | int | None = None, take: int = 20) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_popular_recommendations(store_id=store_id, take=take))

    async def get_basket_recommendations(self, body: dict[str, Any], *, store_id: str | int | None = None) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_basket_recommendations(body, store_id=store_id))

    async def get_complementary_recommendations(self, body: dict[str, Any], *, store_id: str | int | None = None) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_complementary_recommendations(body, store_id=store_id))

    async def get_recent_recommendations(self, *, behavior_type: str | None = None, page: int = 0, take: int = 20, store_id: str | int | None = None) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_recent_recommendations(behavior_type=behavior_type, page=page, take=take, store_id=store_id))

    async def get_recent_recipe_recommendations(self, *, take: int = 20, page: int = 0, behavior_type: str | None = None) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_recent_recipe_recommendations(take=take, page=page, behavior_type=behavior_type))

    async def get_article_sustainability(self, article_id: str | int) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_article_sustainability(article_id))

    # --- Recipe extras (public unless noted) ---

    async def get_recipe_rating(self, recipe_id: str | int) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_recipe_rating(recipe_id))

    async def get_my_recipe_rating(self, recipe_id: str | int) -> dict[str, Any]:
        client = await self._ensure_client()
        return _to_dict(await client.get_my_recipe_rating(recipe_id))

    async def rate_recipe(self, recipe_id: str | int, rating: int) -> Any:
        client = await self._ensure_client()
        return await client.rate_recipe(recipe_id, rating)

    async def get_recipe_comments(self, recipe_id: str | int) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.get_recipe_comments(recipe_id)
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def save_recipe_comment(self, recipe_id: str | int, author_name: str, comment: str) -> Any:
        client = await self._ensure_client()
        return await client.save_recipe_comment(recipe_id, author_name, comment)

    async def get_favorite_recipes(self) -> list[dict[str, Any]]:
        client = await self._ensure_client()
        result = await client.get_favorite_recipes()
        return [_to_dict_or(item) for item in result] if isinstance(result, list) else []

    async def save_favorite_recipe(self, recipe_id: str | int) -> bool:
        client = await self._ensure_client()
        return bool(await client.save_favorite_recipe(recipe_id))

    async def remove_favorite_recipe(self, recipe_id: str | int) -> bool:
        client = await self._ensure_client()
        return bool(await client.remove_favorite_recipe(recipe_id))

    async def get_recipe_category_list(self) -> Any:
        client = await self._ensure_client()
        return await client.get_recipe_categories()

    async def get_recipe_categories_by_id(self, recipe_id: str | int) -> Any:
        client = await self._ensure_client()
        return await client.get_recipe_categories_by_id(recipe_id)

    async def search_recipes_by_ean(self, eans: Any) -> Any:
        client = await self._ensure_client()
        return await client.search_recipes_by_ean(eans)
