# Coop MCP — context for agents and maintainers

`CONTEXT.md` did not exist in this repo before; this file is the single
summary. (A spec index lives in `docs/superpowers/specs/`.)

## What this server is

FastMCP server (`src/coop_mcp/mcp_server.py`) wrapping the `coop-api`
library: recipe search/details/scaling/comparison, categories/filters,
shopping lists, personal offers, loyalty, stores, purchase history.
React MCP Apps UI in `src/coop_mcp/ui/src` (widgets: search results,
recipe detail, comparison), built to single-file HTML in `ui/dist`.

## Recipe search — verified semantics

Upstream (`coop_api.CoopAsyncClient.search_recipes`) accepts only
`query` + `categories` server-side. Everything else is applied
client-side in `coop_api.py:CoopAsyncClient.search_recipes` to the one
returned page — results beyond that page are invisible to the filters.

| Param | Semantics |
|---|---|
| `query` | Free text (cuisine/flavour/concepts). Use structured fields first. |
| `category` | Server-side filter on `categories`. |
| `ingredients` | OR — name/categories/ingredients list contains a value (substring, case-insensitive). |
| `meal_type`, `difficulty`, `special_diet` | Match the flat `categories[]` list (values include diet labels like `vegetariskt (lakto-ovo)`, `Glutenfritt`). OR within a group. |
| `must` / `should` / `must_not` | AND / at-least-one-OR / NOT over `{field, value}` conditions (`field`: `ingredients` \| `categories` \| `name`; strings = free text). |
| `max_time_minutes`, `min_rating` | Numeric; missing/unparseable time is excluded (never treated as 0). Rating 0 or no votes = **unrated**, not low. |
| `sort_by` | `rating` \| `cooking_time` \| `name` (post-filter). |
| `exclude_ids` | Hide already-shown recipes (refinement/replacement). |
| `limit` | 1–50, applied after filtering. |
| Response | Canonical split: `upstream_total` (Coop catalogue count), `returned_count` (fetched before filtering), `filtered_count` (after filtering, before limit), `count_is_partial` (filter active over a subset). Legacy `total`/`returned` retained as aliases. |

Dietary labels ≠ ingredient exclusions. Exclusion is substring matching
on structured fields only and cannot catch hidden/derived ingredients —
never claim "allergen-free"; verify `get_recipe_ingredients`.

Real facet shape (from `test_output.json` fixture):
`results.facets[0].items = [{item: "Typ av rätt"|"Specialkost"|"Måltid"|"Svårighetsgrad"|"Vegetariskt/veganskt"|"Ingrediens"|…, categories: [{item, count, categories:[…]}]}]`.
`get_recipe_filters` returns those groups plus legacy aliases
(`categories`, `meal_types`, …).

## Recipe detail / scaling / comparison

- Detail normalizer (`service._normalize_detail_response`) handles the
  real detail payload: `recipePart[]` → flat `ingredients` +
  `ingredient_groups`, HTML `cookingInstructions` → `instructions[]`,
  `yieldValue`/`numberOfServings` → `servings`, nutrition only when
  non-zero, `image`/`image_url`/`imageUrl` all populated.
- `scale_recipe` errors when original servings are missing — never
  invent a baseline. Textual quantities pass through unscaled.
- `compare_recipes` returns per-recipe details plus
  `comparison.common` / `comparison.differences` for scalar fields and
  `shared_ingredients`. Missing fields stay absent (no inferred
  difficulty). The upstream batch endpoint rejects comma-joined
  `recipeIds` (400, verified live), so the wrapper falls back to
  per-id detail fetches.

## Authentication & routing

- `MCP_API_KEY` (optional): when non-empty, requests to the MCP path require header `MCP-API-Key`; missing/wrong → 401. Unset = open (LAN back-compat). `/healthz`, `/ui/*`, `/assets/*` exempt.
- `MCP_API_PATH` (default `/mcp`): wired into FastMCP `http_app(path=…)`; clients must match it when changed. UI resources (`ui://…`) ride the MCP transport; `/ui` static mount is path-independent.
- Offers: activation only — Coop has no deactivation endpoint, so no `deactivate_offer` tool exists.
- Loyalty: `get_loyalty_bonus_levels` (bonus ladder, not transactions); `get_loyalty_summary` has no year parameter upstream.

## Meal planning (agent-side, via instructions)

Each course/day is a separate search; common dietary rules apply to
every search, course recipes use `exclude_ids` to avoid repeats.
See `SERVER_INSTRUCTIONS` in `mcp_server.py`.

## Tooling

```bash
uv run --extra dev python -m pytest -q
uv run --extra dev python -m ruff check src/
uv run --extra dev python -m mypy src/coop_mcp/
npm --prefix src/coop_mcp/ui run build
```
