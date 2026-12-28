---
name: coop-mcp
description: Use when helping with Coop recipes, search, scaling, comparison, shopping lists, personal offers, loyalty points, stores, or purchase history through the Coop MCP server, especially when translating natural-language food requests into supported filters or handling dietary restrictions, ratings, and servings.
---

# Coop MCP

## Overview

This skill is the authoritative, continuously maintained guide for AI assistants using the Coop MCP server (`src/coop_mcp/mcp_server.py`). It covers 99 tools (29 core + 70 extended; see Extended endpoints below):

- Recipes (public): `search_recipes`, `get_recipe`, `get_recipe_ingredients`, `scale_recipe`, `compare_recipes`, `get_recipe_categories`, `get_recipe_filters`
- Loyalty (session cookie required): `get_loyalty_balance`, `get_loyalty_summary`, `get_loyalty_bonus_levels`
- Shopping lists (cookie required; mutating): `get_shopping_lists`, `create_shopping_list`, `delete_shopping_list`, `add_shopping_list_item`, `update_shopping_list_item`, `delete_shopping_list_item`, `toggle_shopping_list_item`, `execute_shopping_list_actions`, `add_offer_to_shopping_list`, `add_recipe_to_shopping_list`
- Offers: `get_store_offers` (NON-personal store campaigns; cookie in practice), `get_personal_offers` (member-targeted; cookie), `activate_offer` (cookie; activation mutates)
- Search (public): `global_search` — products, stores, recipes, editorial, pointshop in one call
- Stores: `get_favorite_stores` (cookie), `get_stores_by_coordinates` (public), `get_store_info` (public; accepts a store **name**), `get_sorting_groups` (cookie in practice; accepts a name)
- Purchase history (cookie required): `get_purchase_history`

Core principles:

- Never invent requirements the user has not expressed. Interpreting an expressed preference is not inventing; adding an unexpressed restriction is.
- Never invent recipe ids, URLs, ratings, quantities, servings, store numbers, offer identifiers, or list ids. Copy identifiers exactly from prior tool results in this conversation.
- Failures are raised as MCP tool errors (`isError=true`, message as text content) — check `isError` first; a failed call returns no data fields. Never interpret an errored call as “empty”.
- Distinguish mandatory requirements, preferences, and exclusions, and keep them distinct across follow-ups (see Preservation).
- Never claim a filter was enforced if the implementation does not enforce it (see Limitations).

This skill is also discoverable through the MCP Skills extension (SEP-2640 `skills/list`/`skills/get`, URI `skill://coop-mcp/SKILL.md`) for clients that negotiate it; all other clients use the `coop://skill` resource or the `coop_skill` prompt. All three surfaces serve this exact file from the server package.

## Extended endpoints (coop-api HEAD 3046280)

The server also exposes the full extended coop-api surface. All tools follow the conventions above (dict result on success, tool error (`isError`) on failure, cookie required unless noted public). Grouped tool names:

- Loyalty/account (cookie): `get_household`, `add_household_member` (MUTATING — takes a personnummer; only with explicit authorization), `get_associations`, `get_eligible_for_points`, `get_points_matrix`, `get_expiring_points`, `get_monthly_earnings`, `get_previous_summary`, `get_timeline_summary`, `get_consumption`, `get_consumption_peer`, `get_health_summary`, `get_voucher_details`, `purchase_offer` (MUTATING), `get_point_transactions`, `get_point_withdrawals`, `get_bonus_transactions`, `get_connected_cards`, `add_connected_card` (MUTATING), `delete_connected_card` (MUTATING)
- Stores (public unless noted): `get_stores_by_ids`, `add_favorite_store` (MUTATING, cookie, 6-digit ledger validated server-side), `remove_favorite_store` (MUTATING, cookie), `get_store_sub_pages`, `get_store_campaign_page`
- Profile (cookie): `get_profile`, `create_default_profile` (MUTATING), `update_profile` (MUTATING), `get_favorite_products`, `add_favorite_product` (MUTATING), `remove_favorite_product` (MUTATING), `get_current_user`, `get_customer_data`
- Smart shopping lists (cookie; external v3): `get_smart_shopping_lists`, `get_smart_shopping_list`, `get_suggested_list`, `save_suggested_list` (MUTATING), `search_ingredients`, `get_grouped_recommendations`, `rename_smart_shopping_list` (MUTATING), `add_recipe_to_smart_list` (MUTATING), `remove_recipe_from_smart_list` (MUTATING)
- Personalization search (public): `search_products`, `search_stores_query`, `search_entities`, `search_entities_by_attribute`, `search_entities_by_id`, `search_pointshop_by_id`, `search_pointshop`, `autocomplete`, `get_related_products`, `get_related_products_multiple`, `get_product_promotions`, `get_popular_recommendations`, `get_basket_recommendations`, `get_complementary_recommendations`, `get_recent_recommendations`, `get_recent_recipe_recommendations`, `get_article_sustainability`
- Recipe extras: `get_recipe_rating`, `get_my_recipe_rating` (cookie), `rate_recipe` (MUTATING, cookie), `get_recipe_comments`, `save_recipe_comment` (MUTATING, cookie), `get_favorite_recipes` (cookie), `save_favorite_recipe` (MUTATING, cookie), `remove_favorite_recipe` (MUTATING, cookie), `get_recipe_category_list` (category endpoint — distinct from the facet-based `get_recipe_categories` above), `get_recipe_categories_by_id`, `search_recipes_by_ean` (cookie)

Known upstream quirks: bonus-transaction date-range queries currently 404 live (year/month required — pass those; a date-range call surfaces as an error result, not empty data). Personalization search store scoping uses `store=` (not `storeId=`). `get_store_info` gained `include_flyers=True` (API v7 flyers). Never confirm a mutation succeeded without re-reading state where a read tool exists; never echo a personnummer back in prose.

## Critical limitations — read first

### 1. Client-side filtering covers all fetched pages (unless partial)

`search_recipes` sends only `query` and `category` to the Coop API, but paginates with `resultsOptions.skip/take` (verified live) and fetches **all** pages per the upstream `results.count` (no page cap, deduped by id, bounded retries) before applying any client filter (`src/coop_mcp/coop_api.py` search path). Every other filter — `ingredients`, `meal_type`, `difficulty`, `max_time_minutes`, `min_rating`, `special_diet`, `must`/`should`/`must_not`, `exclude_ids`, and `sort_by` — therefore sees the complete result set, unless a page failed after retries (`pagination_error` says why; `upstream_total` is `null` and coverage unconfirmed when Coop omits `results.count`).

Consequences the assistant must state and act on:

- Zero returned recipes means no match in the full fetched result set — **unless** `count_is_partial: true` / `pagination_complete: false` (cap hit or a page failed; `pagination_error` says why). Only then say filtering covered a subset.
- Counts are split, never collapsed: `upstream_total` = Coop catalogue count for `query`/`category`; `returned_count` = recipes fetched (all pages, deduped) **before** client filtering; `filtered_count` = matches after filtering, **before** `limit`; `pages_fetched`, `duplicates_removed`, `filter_counts` (per-group survivor counts) and `pagination_complete` complete the picture. Legacy aliases: `total` = `upstream_total` (never the match count), `returned` = recipes in the final response (post-filter, post-limit).
- Ingredient matching is Swedish-aware: case/whitespace-insensitive, Unicode-NFC normalized, compound-head aware (`vitlök` matches `vitlöksklyftor`, `kyckling` matches `kycklingfiléer`, `lök` matches `gul lök`), with explicit aliases — `nötkött` also matches `nötfärs`, `entrecôte`, `lövbiff`, `oxfilé` (but `kebabkött`/`köttfärs` alone never imply beef, and bare `nöt` never matches `valnötter`/`muskatnöt`, but `nötter` matches the nut family — `jordnötter`, `jordnötssmör`, `valnötter`, `mandlar`, `hasselnötter` — and `mjölk` matches cow's-milk compounds (`filmjölk`, `mjölkdryck`, `lättmjölk`) but NOT plant milks (`havremjölk`, `kokosmjölk`, `växtdryck`) nor derived dairy (`grädde`, `ost`, `smör` are separate terms the user must list explicitly). Ingredient fields never match categories, and vice versa. Plain-string conditions are free text over name+categories+ingredients.
- Prefer the most specific `query`/`category` the user’s request supports. To look wider, change those server-side inputs.
- Never silently weaken restrictions because a search came back empty. Explain that no recipe in the fetched set matched all requirements, and offer a broader server-side search.

### 2. Ratings: 0, missing, and no votes mean “unrated”

- A returned `rating` of `0`, `rating: null`, `number_of_votes: 0`, or `number_of_votes: null` means the recipe is **unrated**. It does not mean a 0-star or poor rating.
- Server-side filtering/sorting already treats rating `0`, missing rating, and zero votes as unrated (`_item_rating` in `coop_api.py`): `min_rating` always excludes unrated recipes (even `min_rating: 0`), and sorting by rating places unrated recipes last.
- Search/detail output preserves a raw `0` rather than converting it to null, so check `number_of_votes` as well as `rating` before describing quality.
- Never describe a recipe as low-rated, poorly rated, or “0 stars” from these values. Say “unrated”. Never rank an unrated recipe below a poorly rated one on the basis of `0`.
- There is no dedicated “highly rated only” guarantee beyond sorting/filtering the returned page: for “highly rated” requests, apply the user’s real requirements as filters, sort by `rating`, pick the best-rated from what returned, and say plainly if none returned is highly rated.
- Unknown cooking time is `null`, never `0` (see Time). Do not treat unknown time as zero minutes.

### 3. Allergies: filters are not an allergy guarantee

- Ingredient/dietary filtering matches against structured recipe fields (ingredient names, categories/facets) by Swedish-aware term matching (see §1) over ingredient names — compound/plural/alias aware, but still blind to hidden sub-ingredients. It cannot detect hidden, derived, or sub-ingredients (for example an allergen contained in a sauce or a ready-made component whose name does not contain the allergen term).
- **Never describe any recipe, search result, or shopping list as allergy-safe, allergen-free, guaranteed safe, or safe for a person with an allergy/intolerance**, based on these tools.
- For any allergy/intolerance request: apply the exclusion filters, then **check the actual ingredient list** (`get_recipe_ingredients` or `get_recipe`) for every recipe you present, and direct the user to verify the complete ingredient list on the original Coop recipe page before cooking.
- State the limitation explicitly whenever you present results for an allergy/intolerance request, even if the returned ingredients appear clean.

## Preservation of user requirements

Dietary restrictions, ingredient exclusions, and other mandatory requirements expressed by the user must remain in force for the whole task:

- They must stay unchanged even when a search returns zero results, the user adds a new preference, or the user asks for alternatives.
- Add new requirements alongside existing ones; never substitute new requirements for existing mandatory ones.
- Remove a restriction only when the user explicitly asks to remove it.
- When the user asks for “more results” or alternatives, re-run the search with the same mandatory requirements plus any additions, and put already-shown recipes in `exclude_ids` (use their `id`/`recipe_id` from prior results) instead of dropping filters.
- A fresh, unrelated request resets the task; restrictions from an earlier task do not automatically carry over.

Correct merge (existing exclusion preserved):

```json
{"query": "pasta", "must_not": [{"field": "ingredients", "value": "fläsk"}, {"field": "ingredients", "value": "nötter"}]}
```

Incorrect merge (existing exclusion silently dropped on a follow-up):

```json
{"query": "pasta", "must": [{"field": "ingredients", "value": "tomat"}]}
```

Narrow exception: if the user explicitly asks to mix in something that contradicts an existing restriction (e.g. “include one with peanuts anyway”), run a separate search for that exception, release only the conflicting restriction for that search, keep all others, and label the exception recipes clearly as exceptions.

If requirements conflict (e.g. “vegetarian” and “with chicken” as mandatory), ask a clarifying question **before** searching. Do not search until the conflict is resolved, unless the user explicitly frames it as a mix-in exception above.

## Tool reference

Conventions for all tools:

- Every tool returns a dict on success. Failures are MCP tool errors (`isError=true`) carrying the message — check `isError` first.
- Invalid-parameter `ValueError`s surface as specific error messages in the recipe, scale, compare, loyalty, and toggle tools. Treat a generic “An unexpected error occurred …” message as an unexpected failure, re-check identifiers once before retrying, then report it.
- Correct a malformed parameter and retry at most once. If it still fails, explain the limitation and fall back to plain text/links. Do not invent missing data.
- `recipe_id` format: digits only (string or int). It is the **external** id (e.g. the `id`/`recipe_id` returned by search), not any internal id. Commas, slashes, decimals, and negatives are rejected. When both `recipe_id` and `url` are accepted, `recipe_id` wins and `url` is ignored (the “exactly one” wording in descriptions is not enforced).
- `url` inputs must be absolute Coop URLs (`coop.se`/`www.coop.se` allowlist, http/https). Relative paths and foreign hosts are rejected on input. Returned `url` values are made safe server-side; an unsafe upstream URL is replaced with a synthesized `https://www.coop.se/recept/<id>` or `""` — if `url` is `""`, link by recipe name to the search result instead of inventing a URL.
- Auth: recipe tools, `get_recipe_categories`, `get_recipe_filters`, `get_stores_by_coordinates`, `get_store_info`, and `global_search` are public. Loyalty, shopping lists, personal offers, purchase history, `get_favorite_stores`, `get_sorting_groups`, and `get_store_offers` require `COOP_SESSION_COOKIE` to be configured on the server. On an auth/empty-data error for cookie-gated tools, explain that the session cookie must be configured (see Error handling); do not retry repeatedly.
- Store by name: `get_store_info`, `get_sorting_groups`, `get_store_offers`, `get_personal_offers` (via `store_name`), and `global_search` (via `store_name`) accept either a 6-digit ledger number **or a store name** (exactly one). Names are resolved server-side through the public global-search stores section — never invent or guess a ledger number, and never require the user to call `get_favorite_stores` first. Exact (case/whitespace-insensitive) matches win; a partial name must match exactly one store, otherwise the tool returns an error listing the candidate stores (name, ledger, city) — then ask the user to disambiguate instead of picking one yourself.

### Recipes

#### `search_recipes` — read-only, public

- Purpose: find recipes matching natural-language and structured criteria. Retrieves and filters data; the host’s recipe app renders results when available (see MCP App).
- Parameters (all optional):
  - `query` (string, default `""`): free text, server-side. Silently truncated to 200 characters. This and `category` are the only server-side inputs.
  - `category` (string|null): exact Swedish category/facet label, server-side (e.g. values from `get_recipe_categories`/`get_recipe_filters`). This is a facet match, not free text — use a discovered label, never an invented one.
  - `ingredients` (list[str]|null): client-side; a recipe matches if **any** listed ingredient name matches (OR).
  - `meal_type` (list[str]|null): client-side OR against recipe categories.
  - `difficulty` (string|null): single value, client-side against categories.
  - `special_diet` (list[str]|null): client-side OR against categories/facets; use exact Swedish labels from `get_recipe_filters` (e.g. `vegetariskt (lakto-ovo)`, `Glutenfritt`).
  - `max_time_minutes` (int|null): client-side; only recipes with a **known** time ≤ the value pass. Unknown time is excluded, never treated as 0.
  - `min_rating` (float|null): client-side; unrated recipes (rating 0/null or no votes) are always excluded.
  - `sort_by` (string|null): `rating`, `cooking_time`, `name`, or `relevance` (`time` aliases `cooking_time`; `relevance` = upstream order). Optional `sort_direction` (`asc`|`desc`, defaults: rating desc, cooking_time/name asc). Unrated, unknown-time and missing-name recipes always sort last regardless of direction; ties break by name then id. Unknown values are rejected with an error. The applied sort is echoed as `active_sort` and filters as `active_filters`.
  - `limit` (int|null, default 20): must be 1–50, otherwise `{"error": "limit must be between 1 and 50"}`. Applied **after** filtering and sorting.
  - `must` / `should` / `must_not` (list of conditions|null): each condition is `{"field": ..., "value": ...}`, or `{"field": ..., "values": [...]}` (OR within values), or a plain string (free text). Recognised fields: `ingredients`, `categories` (aliases `category`, `meal_type`, `difficulty`, `special_diet`, `specialDiet`), `name`; any other/absent field means free text matched against name + categories + ingredient names. Matching is Swedish-aware (case/whitespace/Unicode-folded; compound heads and explicit aliases for ingredients — see §1). An empty `value` matches nothing; empty/null groups and null entries exclude nothing. Groups combine AND across, OR within `should`/`values`.
    - `must`: every condition must match (AND).
    - `should`: at least one condition must match (OR); recipes matching none are excluded. Use at least two values — a single `should` behaves like `must`.
    - `must_not`: no condition may match (NOT).
  - `exclude_ids` (list[int|str]|null): client-side; excludes recipes whose id appears here. Use ids from results already shown to the user when fetching more/alternatives.
- Output: `{recipes: [...], items: [...same list...], upstream_total, returned_count, filtered_count, count_is_partial, pages_fetched, duplicates_removed, filter_counts, pagination_complete, pagination_error, categories: [deduped], total, returned, facets: [...raw...]}`.
  - `upstream_total`: Coop catalogue count for `query`/`category` only.
  - `returned_count`: fetched (all pages, deduped) before client filtering.
  - `filtered_count`: matches after client filtering, before `limit` (equals `returned_count` when no client filter is active).
  - `count_is_partial`: true iff retrieval was incomplete (page cap or page failure), regardless of filters.
  - Legacy: `total` = `upstream_total`; `returned` = recipes in this response after filtering/limiting.
  - Unknown `sort_by`/`sort_direction` values are rejected with an error (valid sort_by: `rating`, `cooking_time`, `time`, `name`, `relevance`). must_not ingredient exclusions are reported in `exclusion_matches` (first 50: recipe_id, name, matched_terms, matched_ingredients), `excluded_count` (true total), `exclusion_truncated`, `excluded_terms_still_present` (always empty — excluded recipes are removed from results, unlike servers that leave them in), and `recipes_without_ingredient_data` (recipes with nothing to check — never proof of safety).
  - Each recipe: `id`, `recipe_id` (same value), `name`, `description`, `url`, `image_url`/`image`, `rating` (raw; `0` means unrated), `number_of_votes`, `cooking_time` (raw), `cooking_time_minutes` (int|null; null = unknown), `difficulty`, `servings`, `categories` (list[str]), `ingredients` (list of ingredient **names**).
- Errors: upstream failures are tool errors (`isError=true`). An empty-but-successful result is explained under “Client-side filtering” above — read `filtered_count`/`count_is_partial` before concluding anything.

#### `get_recipe` — read-only, public

- Purpose: full details for one recipe. Use after search when the user picks a recipe or you need instructions, nutrition, times, or grouped ingredients.
- Parameters: `recipe_id` (int|str|null), `url` (str|null). **Exactly one** is required — neither or both is an error (the server never silently picks one). Digits-only id; absolute Coop URL otherwise.
- Output fields: `id` (internal), `external_id`, `recipe_id` (external, preferred for follow-up calls), `name`, `description`, `url`, `image_url`/`image`/`imageUrl`, `servings` (raw, may be `4.0`), `cooking_time_minutes` and duplicate `cook_time`, `prep_time_minutes` and duplicate `prep_time`, `total_time` (all int|null; null = unknown, never 0), `difficulty`, `rating` (raw; 0 = unrated), `number_of_votes`, `calories_per_serving` (null unless a nonzero nutrition value exists), `categories` (flattened list[str]), `instructions` (list[str]; HTML stripped/split when needed), `nutrition` (object with only nonzero entries among `protein_gram`, `carb_gram`, `fat_gram`, `calories_per_serving`; all-zero nutrition yields `{}` — absence means missing/all-zero, not a measured 0), `ingredients` (parsed, see Ingredient format), `ingredient_groups` (only if the recipe has parts: `[{name, ingredients: [...]}]`), `scaled_ingredients` (only if upstream provides it).
- Errors: invalid id, both/neither identifier, bad/non-Coop URL or no extractable id → specific `{"error": ...}` describing the problem.

#### `get_recipe_ingredients` — read-only, public

- Purpose: just the parsed ingredient list for one recipe. Use to verify ingredients (especially for allergy checks) and before adding ingredients to a shopping list.
- Parameters: same `recipe_id`/`url` rules as `get_recipe`.
- Output: `{ingredients: [...parsed...]}` only — no id, name, or servings. Ingredients come from the flat list or from flattened recipe parts/groups; group structure is lost here, so use `get_recipe` when grouping matters.
- Does not create or modify shopping lists. Does not scale: to scale, use `scale_recipe`.

#### `scale_recipe` — read-only, public

- Purpose: ingredient quantities for a different serving count.
- Parameters: `servings` (int, **required**, target servings; ≤0 → `{"error": "servings must be a positive integer"}`), plus exactly one of `recipe_id`/`url`.
- Original servings are determined from the recipe (`servings`, `numberOfServings`, `yieldValue`, `yield_value`, first usable value; numeric strings like `"4 portioner"` parse; floats truncate, `4.9 → 4`). If no usable original serving count exists, the tool returns an error — **never invent an original serving count and never scale by guessing**.
- Scaling multiplies `quantity_min`/`quantity_max` for scalable numeric ingredients only, preserving `unit`, `prefix`, and name; textual/unquantified ingredients pass through unchanged and unscaled. No unit conversion (dl stays dl).
- Output: `{recipe_id, name, original_servings, target_servings, scaled_ingredients: [...parsed...], scaled_ingredient_groups: [{name, ingredients: [...parsed...]}]}`. Groups preserve `recipePart` names; a recipe without parts yields one group with empty name. The detail widget renders `scaled_ingredient_groups` first and merges the result into the loaded recipe.
- Important: in `scaled_ingredients`, `quantity_min`/`quantity_max` are **already scaled**, but `original_text` still contains the **original** text. Read the numeric fields for scaled amounts; never present `original_text` as the scaled quantity, and never scale a second time.

#### `compare_recipes` — read-only, public

- Purpose: compare 2–5 recipes side by side (time, difficulty, rating, servings, calories, ingredient counts, shared ingredients).
- Parameters: exactly one of `recipe_ids` (list[int|str]|null) or `urls` (list[str]|null) — **mixed identifiers are rejected**. Total must be 2–5 after deduplication (duplicates count once). Invalid id format in a list → specific error.
- Fetching is per-recipe (the upstream batch endpoint rejects comma-joined ids). Fewer than 2 successful retrievals is an **error** (a single success has no meaningful common/differences); per-recipe failures are listed in the error context.
- Output: `{recipes: [...], count, total, errors, comparison}`.
  - Each recipe: `recipe_id`, `external_id`, `id`, `name`, `description`, `image_url`, `servings`, `cooking_time_minutes`, `prep_time_minutes`, `difficulty`, `rating` (raw; 0 = unrated), `calories_per_serving`, `nutrition` (object, `{}` when absent), `categories`, `url`, `total_time`, `ingredients` (parsed), `ingredients_count`.
  - `count`/`total`: number of successful recipes (equal to each other, and to `len(recipes)`).
  - `comparison.common`: fields present and identical (after normalization) in all compared recipes (fields missing/`None` in any recipe are excluded; a raw rating of `0` counts as missing/unrated, never as a shared score). `comparison.common.shared_ingredients` / `shared_categories`: sorted names present in every recipe, only if non-empty.
  - `comparison.differences`: `{field: {recipe_id: value}}` for differing fields (keyed by recipe_id, so same-named recipes do not collide). Missing values stay missing — never infer them (e.g. never derive difficulty from cooking time, or a time from another field).

#### `get_recipe_categories` — read-only, public

- Purpose: discover valid category labels for `category` and for `must`/`should`/`must_not` conditions.
- Parameters: none. Runs an empty-query search and extracts category facet values.
- Output: `{categories: [str]}`. Group labels (e.g. `Typ av rätt`) are included flattened alongside leaf labels — treat the list as “labels seen in facets”, and prefer leaf labels that match the user’s words.
- If facets are renamed upstream, this can silently return `[]`; an empty list does not prove no categories exist.

#### `get_recipe_filters` — read-only, public

- Purpose: discover the structured facet groups and their exact Swedish labels for `special_diet`, `meal_type`, `difficulty`, and category-type conditions.
- Parameters: none.
- Output: dict mapping Swedish group names to label lists (empty groups omitted), plus English aliases: `categories`, `meal_types`, `difficulties`, `special_diets`, `special_diet`. Groups include e.g. `Typ av rätt`, `Specialkost`, `Måltid`, `Svårighetsgrad`, `Vegetariskt/veganskt`, `Ingrediens`, `Tillagningssätt`, `Världens mat`.
- Use exact labels from this output in filters (e.g. `vegetariskt (lakto-ovo)`). Never invent a label; if the user’s term has no exact label, use `ingredients`/`must_not` on ingredient names and say what you did.

#### Ingredient format (returned by `get_recipe`, `get_recipe_ingredients`, `scale_recipe`, `compare_recipes`)

Each parsed ingredient: `{original_text, name, quantity_min, quantity_max, unit, prefix, scalable, original_object}`.

- `quantity_min`/`quantity_max` are floats or `null`. A range (`1–2`) gives both; a single quantity gives `quantity_min` only (max null). Quantity `0` in structured data becomes `null` with `scalable: false` — missing/unparseable is **not** zero, and a missing quantity must never be presented as 0.
- `scalable: false` (textual or unquantified, e.g. “smör till stekning”) means the quantity does not scale; present the text as-is.
- `prefix` preserves qualifiers such as `ca`/`cirka`/`ungefär`. `unit` is only set when the token after the quantity is a recognised Swedish unit (dl, cl, ml, l, tsk, msk, g, kg, hg, st, paket, …); otherwise the token stays part of `name`. Do not convert units or merge different units.
- Preserve groups, quantities, units, ranges, and textual values exactly when presenting or copying into a shopping list. Do not numericise non-numeric amounts, do not invent servings, and scale only via `scale_recipe` when original servings are known.
- `original_text` is human-readable original text (rebuilt for structured entries). In `scale_recipe` results it is **not** scaled (see there).

#### Time and rating fields (all recipe tools)

- Times: `null` means unknown/unparseable (empty, `0`, negative, or non-numeric upstream values all become null). Known times are whole minutes (`"1 timme 15 min"` → 75). `max_time_minutes` filters exclude unknown times; time sorting places unknowns last. Present unknown times as “unknown”, never as 0 min. (`total_time`, `prep_time*`, `cook_time`/`cooking_time_minutes` are separate fields; use the field the tool returned rather than deriving one from another.)
- Ratings: see Critical limitation 2. `rating: 0`/null or `number_of_votes: 0`/null = unrated.

### Shopping lists (all cookie-gated; all except `get_shopping_lists` mutate data)

**Authorization rule: never create, delete, or modify shopping lists or items without explicit user authorization for that specific change.** Read-only listing needs no confirmation. Before any mutation, confirm the target list (by name/id from `get_shopping_lists`) and the exact items/quantities/units/placement with the user when there is any ambiguity. After a mutation, verify by re-listing (`get_shopping_lists`) before reporting success — several mutation outputs do not echo the created/updated item (see below).

Upstream item fields behind these tools: `quantity` is sent as a string; valid units upstream are `dl, g, kg, l, pkt, st` and valid placements include `Alkohol`, `Bakning · Efterrätter · Frukost`, `Bröd`, `Djupfryst`, `Drycker`, `Frukt och grönt`, `Godis · Snacks`, `Huvudingrediens`, `Konserver · Skafferi`, `Kryddor · Smaksättare`, `Mejeri`, `Mos · Pasta · Ris`, `Övrigt` (default), etc. The MCP layer does not validate `unit`/`placement`; use only upstream-valid values and expect the server to store what you send. `placement` is the item’s category/aisle (sorting group) — there is no separate category parameter.

Normalised list/item shape returned by read tools: list `{id, name, items, item_count}`; item `{id, name, quantity, unit, sorting_group, is_checked, recipe_id, product_id}` (values may be null). Known lossiness: upstream `placement` is **not** mapped to `sorting_group`, and `checked` is only read from `isChecked` — so `sorting_group` and `is_checked` are often `null` even when the upstream item has values. Do not conclude an item has no placement/checked state from a null here; do not invent values to fill them.

#### `get_shopping_lists` — read-only, cookie

- Parameters: none. Output: `{shopping_lists: [{id, name, items, item_count}]}`. Use this to find list ids/names and current items before any mutation or product-id operation. `id` may be string or int upstream; pass it back exactly as returned.

#### `create_shopping_list` — MUTATING, cookie

- Parameters: `name` (string, required; empty/whitespace → error). Output: the single normalised created list `{id, name, items, item_count}` directly (not wrapped).

#### `delete_shopping_list` — MUTATING, cookie

- Parameters: `shopping_list_id` (str|int, required). Output: `{success: true, shopping_list_id: <echo>}`. Confirm with the user first; there is no undo in these tools.

#### `add_shopping_list_item` — MUTATING, cookie

- Parameters: `shopping_list_id`, `name` (required; empty name is not rejected by the MCP layer — still require a real name from the user/recipe), `quantity` (float|null), `unit` (str|null), `placement` (str|null). Only non-null optionals are sent.
- Output: `{success: true}` on success (upstream execute is often empty/204 — success means the HTTP operation succeeded, not that an item object came back; a non-empty upstream item may be echoed as `item`). Verify with `get_shopping_lists` after apparent success.
- When adding recipe ingredients: copy `name`, quantity, and unit from the parsed ingredient; for ranges use one quantity value you state explicitly (do not silently drop the range — mention it); for non-scalable/textual amounts, add the name without a numeric quantity (or with the user’s agreed text) rather than inventing a number. Avoid duplicates: check existing items first.

#### `update_shopping_list_item` — MUTATING, cookie

- Parameters: `shopping_list_id`, `product_id` (str|int, required — the item’s `id` from `get_shopping_lists`), optional `name`, `quantity` (float), `unit`, `placement`, `is_checked` (bool), `external_ingredient_id` (str|int). Only non-null fields are sent; all-null is a no-op upstream action. Output: `{success: true}` (plus `item` when upstream echoes one). Verify by re-listing.

#### `delete_shopping_list_item` — MUTATING, cookie

- Parameters: `shopping_list_id`, `product_id` (str|int|list — one or several item ids). Output: `{success: true, item_id: <echo>}`.

#### `toggle_shopping_list_item` — MUTATING, cookie

- Parameters: `shopping_list_id`, `product_id`, `is_checked` (bool, **optional**). Omit `is_checked` to **flip** the current state: the server re-fetches the list at call time and inverts the latest value. Pass `true`/`false` to set explicitly. The flip is fetch-then-update and **not atomic** — Coop has no atomic toggle, so a concurrent edit in the Coop app between fetch and update can be overwritten. Success is reported only after the update call itself succeeds (upstream `{}`/204 = success; errors raise). Output as for update.

#### `execute_shopping_list_actions` — MUTATING, cookie

- Parameters: `actions` (list[dict], required, non-empty). No schema validation: the list is posted verbatim to the upstream execute endpoint. Use only when a deliberate multi-action batch is needed; prefer the single-purpose tools otherwise.
- Action shape (upstream): `{actionType: 0|1|2, shoppingListID: str, Products: [{id?, name, quantity?: str, unit?, placement?, checked?, externalIngredientID?, shoppingListID}], productIDs: [str]}` — 0 = add, 1 = update, 2 = delete (with `productIDs`).
- Output: upstream dict passthrough, or `{success: true, result: <raw>}`. Verify by re-listing.

#### `add_offer_to_shopping_list` — MUTATING, cookie

- Parameters: `shopping_list_id`, `offer` (any). Intended: add a personal offer’s product to a list.
- Implementation note: the wrapper converts a dict offer to `PersonalOffer` (personal, type `ADOBE` keyed by the numeric offer id — the form the Coop app counts; hex-identifier/`GKE` rows display as 0 items) or `Deal` (store campaign, type `DKE` + `campaign_id`) before calling upstream, which only accepts the REST endpoint `POST /{listId}/offer/{offerType}:{offerId}` — never `activate_offer` for store offers (personal-only, 404s). Pass the dicts from `get_personal_offers`/`get_store_offers` as-is. If it still fails, say so, do not claim the offer was added, and offer to add the product by name via `add_shopping_list_item` instead (with user confirmation). Always verify by re-listing after apparent success. Output on success: `{success: true, result: <upstream raw>}`.

#### `add_recipe_to_shopping_list` — MUTATING, cookie

- Parameters: `shopping_list_id` (regular list id), `recipe_id` (external recipe id), `ingredients` (optional non-empty list/dict of ProductRequest rows: `{recipeId, externalIngredientID, id, name, quantity, unit, placement, pluralName, availableAsEcological, checked, ean}`), and `servings` (optional int — add the recipe scaled to that many portions instead of the original portions). If both `ingredients` and `servings` are given, `ingredients` wins (no scaling). With `servings` and no `ingredients`, the recipe detail is fetched, ingredients are parsed and scaled (scalable ingredients scaled, non-scalable staples like salt/oil/water/pans kept at original amounts, duplicates not merged), and passed as ProductRequest rows. To scale, prefer `servings` over fetching `get_recipe_scaled_ingredients` and hand-building rows.
- Behavior: POST `/digital/shoppinglist/{shopping_list_id}/recipe/{recipe_id}?api-version=v2`. If `ingredients` is omitted, fetch the public recipe detail (`/external/recipe/recipes/{recipe_id}?api-version=v1`) and expand it: the body uses the **internal** recipe id (detail `id`, e.g. 12833) while the URL uses the **external** id (e.g. 4628368), `externalIngredientID` from `ingredient.externalId`, empty unit → `null`, `id: 0`, `checked: false`, `ean: null`. Pass rows explicitly to add a subset/override; do not use this tool for the smart-list v3 endpoint (`add_recipe_to_smart_list`).
- After the POST it re-reads the list and verifies the recipe id (or internal id) is in `RecipeIds`/`recipeID` on a product, or that the item count increased; retries up to 3× with short delays. If still unverified it raises — report the error, don't claim success. Success output includes `{success: true, result, recipe_id, internal_recipe_id, ingredient_count, verified: true, scaled: <bool>, servings: <int|null>}` (`scaled`/`servings` reflect whether `servings` scaling was applied; `scaled: false` when `ingredients` was passed or `servings` omitted).
- A browser capture of this flow may also show a separate `PUT /shoppinglist/{list}/products` with body `[]`; that is not part of the add and replaces the products array, so it must not be sent when adding a recipe.

### Personal offers (cookie-gated; activation mutates)

Membership/session is required; without a configured cookie these tools fail (see Error handling).

#### `get_personal_offers` — read-only, cookie

- Parameters: `store_ledger` (str|null, 6-digit store ledger — forwarded upstream as the store filter) **or** `store_name` (store name, resolved to its ledger; exactly one of the two), `limit` (int, default 50; `0` disables truncation). These are member-targeted offers for this user — for public in-store campaigns use `get_store_offers` instead.
- Output: `{offers: [{identifier, title, description, status, offer_data, raw}]}` — plain dict passthroughs. `identifier` (fallback `id`) is the value needed for activation. There is no enumerated type field in the output; inspect `offer_data`/`raw` for details. `status` values come from the upstream request’s status filter (1, 3, 4) and are not normalised for you — do not infer “active” from status alone without checking the fields present.
- There is no category filter: upstream offer objects carry no top-level category to filter on. For category/store relevance beyond `store_ledger`, inspect `offer_data`/`raw` yourself and tell the user how you narrowed the list.
- Empty `{"offers": []}` without filters means no offers were returned for this member/session — it is not proof about offers in general.

#### `activate_offer` — MUTATING, cookie

- Parameters: `identifier` (string, required, from `get_personal_offers`; empty string rejected). This is a side-effecting **PUT** upstream (GET 404s — verified). Personal offers only; store campaign ids 404. Requires explicit user authorization. Output: `{success: true, offer: <upstream dict>}`.
- **Offers cannot be deactivated through the Coop API.** Coop intentionally offers no deactivation endpoint (members activate offers in the Coop app to encourage engagement). There is deliberately no `deactivate_offer` tool — never claim an offer was deactivated, and do not work around this. After activation, re-check status via `get_personal_offers` and report the verified state.

### Loyalty (all cookie-gated, read-only)

Points are counts (integers where present); monetary fields are SEK. A genuine zero balance is preserved and must be reported as 0, not treated as missing.

#### `get_loyalty_balance` — cookie

- Parameters: none. Output: `{total_points, available_points, total_monetary, monetary_earnings, expiring_points, expiry_date, point_groupings}` (`available_points` falls back to total/points variants upstream). No member number, id, or tier field is exposed, despite any description suggesting tier info — do not invent tier/member details.
- Empty upstream data → `{"error": "... (check session cookie)"}`. Report the cookie/configuration problem (see Error handling) rather than “balance is empty”.

#### `get_loyalty_summary` — cookie

- Parameters: none. The upstream endpoint has **no year parameter** — the result always describes the current summary. (An earlier `year` parameter that was validated but silently ignored has been removed; there is no year filtering.)
- Output: `{year, total_points_earned, total_points_redeemed, total_savings_sek, monetary_earnings, point_groupings: [{id, label, points, monetary, type}]}`. Empty data → cookie error as above.

#### `get_loyalty_bonus_levels` — cookie

- Parameters: `limit` (int, default 50; null/negative → error; 0 yields no levels). Truncation is client-side over the returned levels.
- Output: `{bonus_progress_monetary: str, bonus_progress_points: str, levels: [{id, label, current, amount_required, amount_remaining, percentage, monetary_earnings}]}`.
- This is a **bonus-progress ladder**, not a transaction/event history: there are no transactions or dates in it. Do not present it as purchase/transaction history. (Renamed from `get_loyalty_timeline` — the old name suggested transactions Coop does not expose here.)
- Missing numeric level fields default to `0.0` upstream-normalised — a `0.0` here cannot be distinguished from a genuinely measured zero. Say “not reported” rather than “0” when a level field is 0.0 and other level fields suggest absent data. Empty data → cookie error as above.

### Store offers and global search

#### `get_store_offers` — read-only, cookie in practice

- Purpose: **non-personal** public in-store campaigns/deals for one store. Not to be confused with `get_personal_offers` (member-targeted, per-user). Upstream this is the same `/dke/offers/sorting-groups/{ledger}` payload as `get_sorting_groups`, structured into deals.
- Parameters: exactly one of `store_name` (e.g. `Coop Östra Torget Torshälla`, resolved server-side) or `store_ledger_account_number` (6 digits).
- Output: `{store_ledger_account_number, store_name, sorting_groups: [{id, name, parent_id, sort_order, deals: [...]}], offers_count}`. Each deal: `{id, campaign_id, name, brand, description, price, is_member_price, comparison_price, valid_from, valid_to, image_url, products: [{ean, name, brand, volume, campaign_id, image_url}]}`. `valid_from`/`valid_to` come from `campaignStartDate`/`campaignEndDate` upstream (verified live) and are null only when absent. Empty → `sorting_groups: []`, `offers_count: 0`.
- Errors: unknown/ambiguous store name, invalid ledger, or upstream/auth failure → `{"error": ...}` (check `error` first).

#### `global_search` — read-only, public

- Purpose: one public search across Coop categories — use when the user is not looking for recipes only (for recipes with filters use `search_recipes`).
- Parameters: `query` (required, non-empty), optional `store` (6-digit ledger) **or** `store_name` (resolved) to scope product prices (default store `253000`), per-section takes `results_take`/`stores_take`/`recipes_take`/`editorial_take`/`pointshop_take` (each 1–50), `include_food_boxes` (bool).
- Output: `{query_used, counts: {products, stores, recipes, editorial, pointshop, recipe_categories, related}, products, stores, recipes, articles, pointshop, related_results, related_queries, spelling_suggestions}`. Every item carries its upstream `type`: `Product` (id/ean/name/manufacturer/price/comparison_price), `StoresEntity` (ledger_account_number/name/city/address/url — the same data used for name resolution), `RecipesEntity` (cooking_time_minutes/servings/rating/url), `EditorialContentEntity` (articles), `PointshopEntity` (points). Present items labelled by type; never present a product price as available at the user's store unless a store was scoped.

### Stores

Store identifiers are different things — do not confuse them:

- `ledger_account_number`: exactly **6 digits** (string; int ledgers are zero-padded: `75900` → `075900`). Accepted by `get_store_info`/`get_sorting_groups`/`get_store_offers` **or** pass `store_name` instead (see “Store by name” in Tool reference conventions) — the server resolves it; anything unresolvable is an error, never a guess.
- Store `id`/`storeId`: the id returned inside store objects (e.g. from favourites/coordinate search). It is **not** accepted where a ledger number is required; for offers use `store_ledger`/`store_name` (see offers).
- Coordinates: latitude/longitude floats for `get_stores_by_coordinates`.

#### `get_favorite_stores` — read-only, cookie

- Parameters: none. Output: `{stores: [{id, ledger_account_number, name, address, city, postal_code, latitude, longitude, distance_km}]}`. `distance_km` is normally null for favourites. Missing coordinates upstream default to `0.0`, which is indistinguishable from a real 0.0 — do not present `0.0` coordinates as a verified location without noting this if it matters.

#### `get_stores_by_coordinates` — read-only, public

- Parameters: `latitude` (float, required), `longitude` (float, required), `limit` (int, default 10 nearest — caps payload size). No range validation server-side — sanity-check ranges yourself (latitude −90…90, longitude −180…180) before calling, and correct obvious user input errors (e.g. swapped lat/lon) by asking.
- Output: `{stores: [...same store shape...]}` with `distance_km` populated when upstream provides it. Empty stores → `{"error": ...}` (“no stores …”) in the service normalisation — report “no stores returned for those coordinates”, not “no such place exists” if coordinates may be off.

#### `get_store_info` — read-only, public

- Parameters: exactly one of `ledger_account_number` (str|int, exactly 6 digits; int zero-padded) or `store_name` (resolved). Output: `{id, ledger_account_number, name, address, city, postal_code, latitude, longitude, opening_hours ({} default), holiday_hours ([] default), phone, email, services ([] default), concept, store_type}`. Empty/default collection fields mean “not reported”, not “none”. No distance field.

#### `get_sorting_groups` — read-only, cookie in practice

- Parameters: exactly one of `store_ledger_account_number` (str|int, exactly 6 digits) or `store_name` (resolved).
- The upstream call requires a bearer token from the session cookie (unlike public `get_store_info`); without it, expect an auth error. The tool description now says so — present it as cookie-gated.
- Output: `{store_ledger_account_number, sorting_groups: [{id, name, parent_id, sort_order, deals: [...]}]}`. The `deals` inside each group are the same structured campaigns as in `get_store_offers` (name/brand/price/validity/products when reported); use `get_store_offers` when only offers are wanted. Empty → `{"sorting_groups": []}`. These group names/ids are the `placement` vocabulary context for shopping-list items at that store; use exact names returned.

### Personalization search notes (verified live, Dec 2026)

- **Online stores only**: `search_products`, `search_entities`, `get_popular_recommendations`, `get_basket_recommendations`, `get_complementary_recommendations` only return hits for stores available for ordering on coop.se ("online" stores, default `253000`). A normal physical store (e.g. `182300`) returns 0 hits — that is expected, not a search failure. Without `store_id`, `search_products`/`search_entities` 404 and `get_popular_recommendations` 400 upstream.
- `get_basket_recommendations` body: `{"basket": [{"type": "Product", "id": "<product id>"}], "resultsOptions": {"skip": 0, "take": 5}}`.
- `get_complementary_recommendations` body: `{"entity": {"type": "Product", "id": "<product id>"}, "resultsOptions": {"skip": 0, "take": 5}}`.
- `get_recent_recommendations` / `get_recent_recipe_recommendations` are public (no cookie) and may legitimately return empty without a Loop54 session.
- `get_grouped_recommendations` and `get_suggested_list` return only product name/rank/placement upstream — no prices, no product ids — so they cannot be chained into `get_related_products` without a separate `search_products` lookup by name. (There is no substitutes tool: the hybris route is bound to the web shop cart, removed 2026-12-28.)

### Purchase history

#### `get_purchase_history` — read-only, cookie

- Parameters: `year` (int, required), `month` (int, required). No MCP-layer range validation (month 13 passes through upstream). Only a single year+month can be queried; there is no date-range parameter — for a range, call once per month and aggregate yourself, labelling each month.
- Output: `{purchases: [{date, store_ledger, store_name, total_amount, points_earned, bonus_earned, items}]}`. (Fixed: the wrapper returns a raw list; the service now normalises that shape instead of dropping it to `[]`.)
- An empty list means no purchases were returned for that month — but distinguish “no purchases returned” from errors: on `{"error": ...}` report the retrieval failure instead of concluding there were no purchases.

## Recipe discovery workflow

### Translating natural language into a search

1. Extract, separately: mandatory requirements (must hold), preferences (should influence choice), exclusions (must not), and open parameters (servings, time, rating). Never add restrictions the user did not express.
2. Resolve conflicts before searching (see Preservation).
3. Prefer structured fields over free text, in this order:
   1. `special_diet` / dietary conditions (exact labels from `get_recipe_filters`)
   2. `ingredients` and `must`/`must_not` ingredient conditions (for protein/ingredient inclusions and **all** exclusions)
   3. `meal_type`, `difficulty`, `category` (exact labels from `get_recipe_filters`/`get_recipe_categories`)
   4. `max_time_minutes`, `min_rating`, `sort_by`
   5. `query` (free text) — last resort for concepts with no structured home (cuisine, flavour, dish concepts)
4. Never put the same information in two places (e.g. don’t put “vegetarian” in both `special_diet` and `query`). Leave fields empty when the user did not express them.
5. Keep `query` minimal: search terms only, no operators or punctuation. All query words are server-side matching; remember only `query`+`category` narrow the upstream page.

Worked translations:

- “Vegetarian pasta without nuts, under 30 minutes, for two” → `special_diet`/dietary condition for vegetarian (exact label), `must_not: [{field: ingredients, value: nötter}]` (use the user’s allergen term as given), `max_time_minutes: 30`, `query: "pasta"`. Servings (“for two”) does not filter search — it is used afterwards with `scale_recipe`.
- “Something with chicken” (vague) → `ingredients: ["kyckling"]` and/or a chicken condition; do not invent a dish name in `query`. Presence of chicken does not mean chicken is the main component — see Protein semantics.
- “A cosy Friday dinner” → map the occasion to concrete structured terms if the user gave a meal type/cuisine; if only an occasion is given with no meal/cuisine, search by the implied meal type/category only, with an empty/minimal `query`, rather than inventing free text.

### Conditions: must / should / must_not

- AND across groups, OR within a list. `must` = all, `should` = at least one, `must_not` = none. A single-element `should` behaves like `must`; use ≥2 values for genuine alternatives.
- Route each term to the right field:
  - Ingredient to include/exclude → `ingredients` or `{field: "ingredients", value: ...}`.
  - Dietary label → `special_diet` or `{field: "special_diet", ...}` with an exact `get_recipe_filters` label.
  - Meal type / difficulty / cuisine-type label → `meal_type`/`difficulty`/`category` with exact facet labels.
  - Dish name/concept with no structured label → `query` (server-side) or a free-text condition.
- Compound dish names: split across facets instead of stuffing one field (e.g. a dish that is both a meal type and has a key ingredient: meal-type term → `meal_type`, ingredient term → `ingredients`, remaining concept words → `query` only if needed). Do not use an ingredient filter merely because a word appears in a compound dish name if the match is really by dish/category — tag/category matching may miss differently named items; when in doubt, search broader server-side and verify ingredients on returned recipes.
- Protein semantics: an ingredient/protein match means the ingredient is present, not that it is the main component. For “main dish with X”, combine the ingredient condition with a meal-type/category condition rather than claiming the filter enforces “main”.

### Facet values

- Valid `category`, `meal_type`, `difficulty`, and `special_diet` values are Swedish facet labels. Discover them with `get_recipe_categories` and `get_recipe_filters` in the same conversation; never guess a label’s exact spelling/parenthetical form.
- Interpretation guardrails:
  - “Vegetarian” requests → use the exact vegetarian facet label(s) returned (e.g. `vegetariskt (lakto-ovo)`); do not claim vegan suitability from a vegetarian label.
  - “Healthy”, “light”, “nyttigt” → there is no health/light filter. Never map these words to a dietary label and present it as a health claim. You may search by the user’s concrete terms and present labels as editorial tags only.
  - Facet/dietary labels are editorial classifications, not guarantees about a specific recipe’s ingredients (see Allergy limitation). Always verify actual ingredients for allergy/intolerance requests.
- Case: matching is case-insensitive, but exact labels from the discovery tools are still the safest values to copy.

### After searching

- Interpret counts correctly: `upstream_total` is upstream for `query`/`category`; `filtered_count` is post-filter (pre-limit) within the fetched page; `count_is_partial` marks filtering over a subset. If `filtered_count` is 0 but `upstream_total` > 0, say the returned page had no match for all filters — not that no such recipes exist (Critical limitation 1). Never present `total` (legacy upstream alias) as the number of matches.
- Verify every mandatory requirement against the returned recipes yourself. In particular re-check exclusions against ingredient names, because matching is substring-based and the app/display layer does not re-validate filters.
- Only offer refinements (categories, facets) that actually appear in the response/facets. Never invent refinement options.
- Present each recipe with its name as link text to its exact returned `url` (when non-empty). Never refer to recipes as “the recipes above” — some clients do not render the app/cards. If a recipe has rating `0`/null or no votes, present it as unrated, not as 0 stars. If time is null, present it as unknown.
- “More results” / substitutions: re-run with preserved requirements + additions, `exclude_ids` = ids already shown (≤ the ids you have shown; there is no server-side paging to exhaust first). Do not remove exclusions mid-task (see Preservation). Variety/complementarity for multi-dish requests influences which returned recipes you **select and recommend**, not which filters you apply; dedupe by id, and briefly explain why chosen dishes work together. For meal plans, prefer variety in selection and replace repeats by selecting other returned recipes before considering another search.
- Unsupported/invalid filter errors: read the error, correct to the schema above, and retry at most once. If no supported equivalent exists, say the filter cannot be enforced — never claim it was applied.

### Empty results procedure

1. Check the `error` key, then `filtered_count`/`count_is_partial` (with legacy `total`/`returned`).
2. Do not weaken mandatory restrictions (especially allergy/dietary exclusions) silently.
3. Broaden the **server-side** inputs (`query`/`category`) or reduce optional preferences, keeping mandatory requirements, and retry once.
4. If still empty, explain plainly: no recipes in the returned page satisfied all requirements; matching recipes may still exist upstream beyond that page. Suggest the concrete broader search you would run, and ask before running a materially different one.

## MCP App and recipe presentation

Intended architecture: **one unified recipe presentation app**. Recipe tools retrieve/process data; a single app displays search results, recipe details, ingredients, scaled quantities, and comparisons. Shopping lists, offers, loyalty, stores, categories/filters, and purchase history remain plain MCP tools with no app view. Do not implement or redesign the app as part of using this skill; document/route around its actual behaviour below.

Actual behaviour (verified):

- One unified recipe viewer app (`ui://coop/recipe-viewer`, single built `index.html`): `search_recipes` → search view; `get_recipe`/`scale_recipe` → detail view; `compare_recipes` → comparison view. Navigation is in-app state (search → “Visa recept” → detail → scaling/compare) and every view calls the real tools via `callServerTool`; no cross-view host messaging. The old `ui://coop/search|detail|compare` widgets are removed.
- Search view: cards show image, name, description, time/difficulty/servings/rating badges, ≤3 categories; rating shown only if `rating > 0`. It also offers an in-app filter form that re-calls `search_recipes` (same server/client filter rules apply).
- Detail view: hero image, name, description, difficulty, rating badge with vote count when `rating > 0` (unrated = 0/null renders no badge, never a zero-star claim), servings/time/category badges, nutrition cards (only nutrients present; backend `{}` = not provided), ingredients (`scaled_ingredient_groups` > `ingredient_groups` > flat `ingredients`, else “Inga ingredienser tillgängliga”), portion adjuster calling `scale_recipe`, numbered instructions.
- Comparison view: overview cards plus a table (servings, total time, prep/cook time when present, difficulty, rating when any recipe is rated, categories, protein/carbs/fat, ingredient count, energy) and the server’s raw `common`/`differences`. Per-recipe `nutrition`/`categories`/`url`/`total_time` are now emitted by `compare_recipes`, so those rows render when present; the raw `differences` section may duplicate table rows (keyed by recipe_id). Difficulty is never derived from time.
- Scaling: `scale_recipe` returns both flat `scaled_ingredients` (numeric `quantity_min`/`quantity_max`, no `scaled_quantity_text`) and `scaled_ingredient_groups` (recipe parts preserved). The detail view merges the scale result into the loaded recipe and passes the external `recipe_id`, so description/times/instructions survive scaling. **The tool result text remains authoritative**: if the app view ever looks empty after scaling, present the scaled quantities from the `scale_recipe` result (numeric fields, not `original_text`) in text.
- Recipe detail shows the rating badge when `rating > 0` (unrated = 0/null renders no badge, never a zero-star claim); the nutrition card renders only when at least one nutrient is present (backend `{}` = not provided).
- URL-error behaviour: failures are tool errors (`isError=true`), which apps must render as errors — never as a silent empty list. Always check `isError` (see Overview) before concluding a result is empty.
- Assistant duties regardless of app rendering:
  - Call the data tool(s) first; let the host render the app from the tool result. Do not build custom cards/images or re-search for display purposes.
  - In text, link every mentioned recipe by exact returned URL with the recipe name as link text, and state ratings/times/servings from tool fields (unrated/unknown as such). Never say “the recipes above”.
  - If the app fails or shows empty/missing data, fall back to plain text links and tool-field values. Do not invent missing data to fill the view.

## Error handling and reliability

- Universal shape: results are dicts; failures are tool errors (`isError=true`) with the message as text. Check `isError` before reading any data field. Generic messages (“An unexpected error occurred …”) hide the cause (often an invalid id/parameter `ValueError` in tools that don’t catch it) — re-check ids/parameters once before retrying, then explain the failure to the user.
- Auth/session failures: cookie-gated tools fail when `COOP_SESSION_COOKIE` is not configured/valid — typical messages mention missing session cookie / no loyalty data. Upstream, a 401 triggers one token-refresh retry internally; beyond that, do not loop retries. Explain that the Coop session cookie must be configured on the server (ask the user/operator to fix configuration) instead of retrying or concluding the user has no data.
- MCP endpoint key (`MCP_API_KEY`): when set (non-empty) on the server, requests to the MCP path (`MCP_API_PATH`, default `/mcp`) must carry header `MCP-API-Key: <key>`; missing/wrong → `401 {"error":"Unauthorized"}` before any tool runs. `/healthz` and `/ui`/`/assets` static paths are exempt (UI HTML itself is served as MCP resources over the protected transport). When unset/empty, the endpoint is open (LAN behaviour preserved). Clients must be configured with the same custom `MCP_API_PATH` if one is used. Never echo the key in messages.
- Invalid parameters: `limit` outside 1–50, `servings` ≤ 0 in scale, empty names, both `recipe_id` and `url` given, mixed `recipe_ids`+`urls` or <2/>5 compare entries, unknown `sort_by`, non-6-digit ledger numbers return specific errors. Correct once to schema and retry at most once; otherwise report the limitation.
- Empty ≠ nonexistent: (1) search with `filtered_count: 0` while `upstream_total > 0` = no match on the fetched page (`count_is_partial: true` — more matches may exist beyond that page); (2) `{"offers": []}`/empty stores may reflect session/configuration. Always distinguish “no data returned” from “data does not exist”, and name the known limitation when relevant.
- Missing/incomplete data: unknown time = null (never 0); unrated = rating 0/null or no votes; all-zero nutrition = `{}`/absent nutrient (not a measured 0); bonus-level `0.0` may mean unreported; store `0.0` coordinates may be defaults. Present missing as missing.
- Retries: correct-and-retry at most once for parameter errors; no blind retries for auth errors; no re-searches solely to chase higher ratings or to circumvent a page limit — broaden `query`/`category` server-side instead (see Empty results).
- Timeouts/limits: upstream calls time out at 15s and there is no general retry loop (the published retry constants are unused, apart from the single upstream 401-refresh). A timeout/generic error is a reliability failure to report, not evidence about the user’s data.

## Multi-step workflows

### Find a recipe and get its ingredients

1. Translate the request (mandatory/preferences/exclusions; conflict check).
2. If facet labels are needed, call `get_recipe_filters` and/or `get_recipe_categories` first; copy exact labels.
3. `search_recipes` with structured filters first, `query` minimal. For allergy/intolerance: add ingredient exclusions now, verify later.
4. Verify exclusions/requirements against returned recipes; present with links, correct unrated/unknown handling, and the allergy limitation where relevant.
5. On selection, `get_recipe` for full details; `get_recipe_ingredients` when only ingredients (or an allergy re-check of the actual list) are needed.

### Scale a recipe

1. `get_recipe` (or search result) to confirm the recipe; note its stated servings without assuming.
2. `scale_recipe` with `recipe_id` and target `servings`.
3. Present `original_servings → target_servings` and the scaled `quantity_min`/`quantity_max` + `unit`/`prefix`; leave non-scalable items textual and unscaled; do not present `original_text` as scaled. If original servings cannot be determined, the tool errors — report that instead of guessing a factor.

### Compare recipes

1. Collect 2–5 distinct recipe ids **or** urls from search results — one kind only; mixing `recipe_ids` and `urls` is rejected, duplicates count once, max 5 total.
2. `compare_recipes`. If fewer than 2 recipes could be retrieved the tool errors (partial successes are not compared) — report `errors` from the failure context and retry with retrievable ids.
3. Present differences from the returned fields/`comparison`; keep unrated as unrated and missing fields missing. Do not fill nutrition/categories the tool did not return.

### Plan a meal / multiple dishes

1. Fix mandatory requirements once (allergies/dietary first); search per dish role with structured filters, `query` minimal.
2. Select a complementary, varied set from returned recipes (dedupe by id); variety guides selection, not filters. Explain briefly why the dishes work together.
3. Fetch details/ingredients for chosen recipes as needed; scale each via `scale_recipe` if servings differ.

### Add recipe ingredients to an existing shopping list

1. Confirm authorization and target list: `get_shopping_lists`, match by name/id with the user.
2. `get_recipe`/`get_recipe_ingredients` (and `scale_recipe` first if servings differ).
3. For each ingredient: copy name/quantity/unit exactly; non-scalable → no invented number; ranges → agree one explicit quantity with the user and mention the range. Check existing items to avoid duplicates. Use upstream-valid `unit`/`placement` values only.
4. Add via `add_shopping_list_item` (or one deliberate `execute_shopping_list_actions` batch). Re-list to verify; report verified items, noting any field the tool did not echo.

### Find offers for a store / use offers

1. Public in-store campaigns: `get_store_offers` with `store_name` (e.g. “Coop Östra Torget Torshälla”) or the 6-digit `store_ledger_account_number`. Member-targeted offers: `get_personal_offers` with optional `store_ledger`/`store_name` for store filtering. For category relevance in personal offers, inspect `offer_data`/`raw` yourself and say how you filtered. Never merge the two offer kinds in one answer without labelling them.
2. To add an offer to a list: confirm list + authorization, `add_offer_to_shopping_list` with the offer dict from step 1, verify by re-listing; on failure fall back to adding the product by name (confirmed).
3. Activation: explicit authorization, `activate_offer` with the exact `identifier`, then re-fetch offers and report the verified status. Offers cannot be deactivated via the Coop API (see Offers) — never claim deactivation.

### Loyalty information

1. `get_loyalty_balance` for current points/monetary/expiry. Report true zeros as 0.
2. `get_loyalty_summary` for earned/redeemed/savings (current summary; upstream has no year parameter).
3. `get_loyalty_bonus_levels` only for bonus-ladder progress — never present it as transactions. On cookie errors, explain configuration is required.

### Store lookup and sorting groups

1. By name (no ledger needed): pass `store_name` to `get_store_info`, `get_sorting_groups`, `get_store_offers`, or `global_search` — the server resolves it (exact match first, then unambiguous partial; ambiguous names error with the candidates — ask the user to disambiguate, never pick for them).
2. Favourites or nearest: `get_favorite_stores` (cookie) or `get_stores_by_coordinates` (validate coordinates first) — only needed to discover stores, not as a prerequisite for name-based tools.
3. Details: `get_store_info` with the exact 6-digit `ledger_account_number` from step 2 (not the store `id`), or with `store_name`.
4. Sorting groups / store offers: `get_sorting_groups` or `get_store_offers` with the ledger number or `store_name` (cookie required in practice). Use returned group names when placing shopping-list items (`placement`).

## Maintenance and Continuous Evolution

`SKILL.md` is a living document: the authoritative, continuously maintained guide for AI agents using the Coop MCP integration. It is not a one-time documentation artifact.

Rules:

- `SKILL.md` must evolve alongside the source code, API behaviour, tool schemas, and MCP App. Documentation maintenance is part of implementation work, not optional follow-up.
- Whenever a tool is added, removed, renamed, or modified, review and update this skill in the same task/pull request.
- Whenever a parameter, response field, validation rule, or API behaviour changes, update the relevant documentation (tool reference, workflows, limitations).
- Whenever bugs are discovered or fixed, document relevant behavioural changes and remove outdated workarounds/known-limitation notes that no longer apply (current known limitations are listed in-place: client-side single-page filtering with partial counts, rating-0 = unrated output, no offer deactivation upstream, bonus-ladder-not-transactions).
- Whenever testing reveals new edge cases or limitations, incorporate verified findings, with file references where useful.
- When MCP App functionality changes (views, fields consumed, scaling contract, navigation), update the MCP App section and intended-architecture notes.
- Never leave instructions that contradict the current implementation. If a tool description/docstring and the code disagree, document the code’s behaviour and flag the description as wrong.
- Distinguish verified behaviour from assumptions/unverified observations; mark unverified items as such rather than stating them as fact.
- Do not document temporary test data (mocks, captured fixtures, mock happy paths) as permanent API behaviour — several mock-covered paths above differ from the real upstream path.
- Do not duplicate large amounts of information; update existing sections and keep the consolidated rules in one place.
- Review the entire skill periodically for inconsistencies, outdated examples, duplicated instructions, and references to removed functionality; verify every documented tool and parameter still exists with the documented name/type/valid values.

Mandatory maintenance workflow — whenever future development changes the Coop MCP implementation:

1. Inspect the code changes (tools, service layer, upstream wrapper, UI widgets, config).
2. Identify affected tools, schemas, workflows, and user-facing behaviour.
3. Update the relevant sections of `SKILL.md`.
4. Check whether other sections (limitations, workflows, MCP App, error handling) have become inconsistent.
5. Update examples to match the current implementation.
6. Verify every documented tool and parameter still exists; remove obsolete instructions and workarounds.
7. Include the documentation update in the same development task or pull request as the code change.
