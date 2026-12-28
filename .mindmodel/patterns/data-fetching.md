# Patterns Data Fetching

**Category**: Patterns
**Constraint ID**: DF-001
**Title**: Search semantics — only query+category are server-side; all other filters run client-side over ALL fetched pages (deduped by id)
**Description**: The upstream Coop search endpoint supports only `query` + `category` server-side. Every other filter (must/should/must_not, ingredients, category/meal_type/difficulty/special_diet, sort_by/sort_direction, exclude_ids, limit) is applied client-side, but over the complete result set: all upstream pages are fetched (paginated via skip/take per `results.count`), duplicates removed by id. Response counts are split: `upstream_total` (Coop catalogue count for query/category), `returned_count` (recipes fetched, all pages, deduped, before client filtering), `filtered_count` (matches after filtering, before limit); `pages_fetched`, `duplicates_removed`, `filter_counts`, and `pagination_complete` report the fetch/filter picture.
**Rationale**: Filtering only the first page would silently drop matches; dedup by id keeps the result set stable; split counts make it possible to tell upstream vs client-filtered vs limited results apart.
**Severity**: High
**Layer**: Code
**References**: mm-pattern-discoverer output; search_recipes tool description; src/coop_mcp/service.py search implementation

## Rules
- Send only `query` and `category` to the upstream search endpoint.
- Fetch all upstream pages (skip/take pagination per `results.count`) and dedup by id before applying client-side filters.
- Apply client-side filters (must/should/must_not, ingredients, category/meal_type/difficulty/special_diet, sort, exclude_ids, limit) to the deduped full set.
- Report split counts: `upstream_total`, `returned_count`, `filtered_count`, plus `pages_fetched`, `duplicates_removed`, `filter_counts`, `pagination_complete`.

## Examples

### Only query+category go upstream
```python
body = {"query": query, "category": category}  # other filters are client-side
```

### Client-side filtering over all pages
```python
recipes = await fetch_all_pages(query, category)  # deduped by id
filtered = apply_filters(recipes, must=..., should=..., must_not=..., exclude_ids=...)
```

## Anti-patterns

### Filtering only the first page
```python
# BAD: limit results to the first upstream page, then filter
first_page = (await client.search(query, category, skip=0, take=limit))["results"]
return [r for r in first_page if matches(r)]
```
