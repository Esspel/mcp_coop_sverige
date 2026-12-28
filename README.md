# Coop Sverige MCP Server (Coop Sweden API)

[![MCP Compatible](https://img.shields.io/badge/MCP-Model%20Context%20Protocol-008A14)](https://modelcontextprotocol.io)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Listed on Best MCP](https://bestmcp.it/badge/github/Esspel/mcp_coop_sverige.svg)](https://bestmcp.it/e-commerce-retail/mcp-coop-sverige/?utm_source=github&utm_medium=readme_badge&utm_campaign=badge)

An open-source **Model Context Protocol (MCP) server for Coop Sverige (Coop Sweden)** built with FastMCP. Connect **Claude Desktop, Cursor, ChatGPT, or Windsurf** directly to Coop's Swedish grocery ecosystem to search and scale recipes, manage digital shopping lists (*inköpslistor*), activate personal member offers (*personliga erbjudanden*), check weekly store deals (*butikserbjudanden*), and inspect Coop loyalty bonus points.

## Example Prompts

Once connected, you can ask your AI assistant things like:
- *"Sök efter snabba kycklingrecept på Coop utan nötter och skala om till 6 portioner."*
- *"Vilka personliga erbjudanden har jag på Coop just nu, och vilka kampanjer gäller på Coop Östra Torget Torshälla?"*
- *"Lägg till alla ingredienser för receptet i min inköpslista på Coop."*
- *"Hur många Coop-poäng och vilket bonussaldo har jag?"*

## Quick Client Configuration (Streamable HTTP)

Add this to your MCP client configuration (e.g. Cursor, Claude Desktop via `mcp-remote`, or any HTTP-capable MCP host):

```json
{
  "mcpServers": {
    "coop-sverige": {
      "type": "http",
      "url": "http://localhost:8001/mcp",
      "headers": {
        "MCP-API-Key": "your_mcp_api_key_here"
      }
    }
  }
}
```

## Overview

This server wraps the Coop API and exposes tools for recipe management, loyalty program, shopping lists, personal offers, store information, and purchase history.

## Configuration

| Variable | Description | Required |
|----------|-------------|----------|
| `COOP_SESSION_COOKIE` | Session cookie for authenticated Coop features (loyalty, shopping lists, offers, purchase history) | No |
| `MCP_API_KEY` | API key to protect the MCP endpoint (leave empty to disable). When set, MCP clients must send header `MCP-API-Key: <key>`; missing/wrong → `401`. `/healthz` and `/ui` assets are exempt | No |
| `MCP_HOST` | Server host (default: 0.0.0.0) | No |
| `MCP_PORT` | Server port (default: 8000) | No |
| `MCP_API_PATH` | MCP endpoint path (default: /mcp). Clients/plugin config must use the same path when changed | No |

**Note:** Coop subscription keys are handled internally by the `coop-api` library based on the API endpoint being called. No `COOP_SUBSCRIPTION_KEY` configuration is needed.

## Running the Server

### With Docker Compose (Recommended)

```bash
docker compose build
docker compose up -d
```

The MCP endpoint will be available at `http://localhost:8001/mcp`.

### With Environment Variables

Create a `.env` file:

```env
COOP_SESSION_COOKIE=your_session_cookie_here
MCP_API_KEY=your_mcp_api_key_here
```

Then run:

```bash
docker compose up -d
```

## Development

### Install

```bash
pip install -e .
```

### Run Tests

```bash
python -m pytest tests/ -v
```

### Lint & Type Check

```bash
python -m ruff check src/
python -m mypy src/
```

### Run Server Locally

```bash
python -m coop_mcp
```

Server runs on `0.0.0.0:8000` with MCP endpoint at `/mcp` (or `MCP_API_PATH`).

**Authentication (`MCP_API_KEY`):** if set, send header `MCP-API-Key: <key>` with MCP requests (e.g. `curl -H "MCP-API-Key: …"` or your MCP client's header config). Unset/empty = endpoint open (previous LAN behaviour).

## MCP Tools

### Recipe Tools

| Tool | Swedish | Description |
|------|---------|-------------|
| `search_recipes` | Sök recept | Search recipes |
| `get_recipe` | Hämta recept | Get full recipe details |
| `get_recipe_ingredients` | Hämta receptingredienser | Get structured ingredients |
| `scale_recipe` | Skalera recept | Scale ingredients to different servings |
| `compare_recipes` | Jämför recept | Compare multiple recipes side by side |
| `get_recipe_categories` | Hämta receptkategorier | Get available recipe categories |
| `get_recipe_filters` | Hämta receptfilter | Get available filter values |

### Loyalty Tools (require `COOP_SESSION_COOKIE`)

| Tool | Swedish | Description |
|------|---------|-------------|
| `get_loyalty_balance` | Hämta lojalitetssaldo | Get current bonus balance |
| `get_loyalty_summary` | Hämta lojalitetssammanfattning | Get loyalty summary with tier info |
| `get_loyalty_bonus_levels` | Hämta bonusnivåer | Get bonus-progress levels (points ladder — not a transaction history) |

### Shopping List Tools (require `COOP_SESSION_COOKIE`)

| Tool | Swedish | Description |
|------|---------|-------------|
| `get_shopping_lists` | Hämta inköpslistor | List all shopping lists |
| `create_shopping_list` | Skapa inköpslista | Create a new shopping list |
| `delete_shopping_list` | Ta bort inköpslista | Delete a shopping list |
| `add_shopping_list_item` | Lägg till i inköpslista | Add item to shopping list |
| `update_shopping_list_item` | Uppdatera inköpslista | Update item in shopping list |
| `delete_shopping_list_item` | Ta bort från inköpslista | Delete item from shopping list |
| `toggle_shopping_list_item` | Markera/avmarkera artikel | Toggle item checked status |
| `execute_shopping_list_actions` | Utför inköpslista-aktioner | Execute multiple actions at once |
| `add_offer_to_shopping_list` | Lägg till erbjudande i lista | Add personal offer to shopping list |
| `add_recipe_to_shopping_list` | Lägg recept i inköpslista | Add a recipe's ingredients to a regular list (omit `ingredients` for the full recipe; verifies by re-listing) |

### Personal Offers Tools (require `COOP_SESSION_COOKIE`)

| Tool | Swedish | Description |
|------|---------|-------------|
| `get_personal_offers` | Hämta personliga erbjudanden | Get personal (member-targeted) offers; optional `store_ledger` or `store_name` filter |
| `activate_offer` | Aktivera erbjudande | Activate a personal offer (offers cannot be deactivated via the Coop API — no such tool) |

### Store Offers & Global Search Tools

| Tool | Swedish | Description |
|------|---------|-------------|
| `get_store_offers` | Hämta butikserbjudanden | Get NON-personal store campaigns/deals for one store (cookie in practice) |
| `global_search` | Globalt sök | Search products, stores, recipes, articles and pointshop in one call (public) |

### Store Tools

| Tool | Swedish | Description |
|------|---------|-------------|
| `get_favorite_stores` | Hämta favoritbutiker | Get user's favorite stores |
| `get_stores_by_coordinates` | Hitta butiker nära koordinater | Find stores near coordinates |
| `get_store_info` | Hämta butiksinfo | Get detailed store information — by 6-digit ledger number **or store name** |
| `get_sorting_groups` | Hämta sorteringsgrupper | Get store sorting groups (aisles) with campaign deals — by ledger number or store name |

**Store-name resolution:** `get_store_info`, `get_sorting_groups`, `get_store_offers`, `get_personal_offers` (via `store_name`), and `global_search` (via `store_name`) accept either a 6-digit ledger account number or a store name such as `Coop Östra Torget Torshälla`. Names are resolved server-side against the public global-search stores index (exact match first, then an unambiguous partial match); ambiguous names return an error listing the candidate stores, and a ledger number is never guessed. Example: `get_store_offers(store_name="Coop Östra Torget Torshälla")` — the user does not need to know the ledger number, and does not need to call `get_favorite_stores` first.

### Purchase History Tools (require `COOP_SESSION_COOKIE`)

| Tool | Swedish | Description |
|------|---------|-------------|
| `get_purchase_history` | Hämta köphistorik | Get purchase history |

## Filter Semantics (Recipe Search)

Upstream Coop search supports only `query` + `category` server-side; all
other filters are applied client-side — but over **all fetched pages**
(upstream `results.count` paginated via skip/take, deduped by id), not just
the first page. Unless `count_is_partial`/`pagination_complete` says
otherwise, filtering covers the complete result set for the query/category.

- **ingredients**: OR — recipe contains at least one listed ingredient
- **category / meal_type / difficulty / special_diet**: matched against the recipe's flat `categories` list; OR within a group, AND across groups
- **must**: AND — all `{field, value}` conditions must match (`field`: `ingredients` | `categories` | `name`)
- **should**: OR — at least one must match (excludes none-matching)
- **must_not**: NOT — matches are removed from the final results, and reported in `exclusion_matches` (capped at 50; `excluded_count` is the true total, `exclusion_truncated` flags the cap, `excluded_terms_still_present` must be empty). Use for concrete foods, e.g. `{field: "ingredients", value: "svamp"}`. Swedish-aware: `nötter` matches the nut family (`jordnötter`, `valnötter`, `mandlar`), bare `nöt` does not match `valnötter`/`muskatnöt`; `mjölk` matches cow's-milk compounds (`filmjölk`) but not plant milks (`havremjölk`) or derived dairy (`grädde`/`ost` are separate terms). Recipes with no ingredient data are counted in `recipes_without_ingredient_data` — missing data is not proof of safety.
- **exclude_ids**: hide already-shown recipe ids (refinement / meal-plan replacement)
- **sort_by**: `rating` | `cooking_time` | `name` | `relevance`, plus optional `sort_direction` (`asc`/`desc`; defaults rating desc, time/name asc). Unrated/unknown-time/missing-name always sort last; `active_sort`/`active_filters` echo what was applied.
- **Response**: `upstream_total` = Coop catalogue count for `query`/`category`, `returned_count` = fetched before filtering, `filtered_count` = matches after filtering before `limit`; legacy `total` = `upstream_total`, `returned` = recipes in the response.

Dietary labels (in `special_diet`) are not ingredient guarantees: matching
runs on structured ingredient names (which cannot see hidden ingredients in
sauces/stocks), so always verify the full ingredient list for allergies.
Rating `0`/missing votes means *unrated*.
See `docs/CONTEXT.md` for the full semantics and meal-planning guidance.

## Scale Recipe

The `scale_recipe` tool handles various formats for the original servings value:

- Numeric: `4`, `4.0`
- String numbers: `"4"`
- Swedish text: `"4 portioner"`, `"10 stycken"`, `"Ca 6 portioner"`

If the original servings cannot be determined, the tool returns a clear error message instead of failing with a TypeError.

## Agent Skill (SKILL.md via MCP)

The bundled agent skill (`src/coop_mcp/SKILL.md`, mirrored byte-identically at
`.claude/skills/coop-mcp/SKILL.md`) is exposed three ways, all serving the same bytes:

1. **MCP Skills extension (SEP-2640)** — clients that negotiate
   `io.modelcontextprotocol/skills` discover it with `skills/list` and retrieve it
   with `skills/get` (URI `skill://coop-mcp/SKILL.md`), then read the file as a
   `skill://coop-mcp/SKILL.md` resource. Implemented via FastMCP's
   `SkillCatalogProvider` (`Skill.from_files` over the packaged `SKILL.md`).
2. **Fallback resource** — `coop://skill` (`resources/read`) for any client.
3. **Fallback prompt** — `coop_skill` (`prompts/get`).

The server `instructions` point clients at the skill. Clients that support
neither the extension nor resources/prompts will not auto-discover it — that is
a client limitation, not a server one.

## Recipe Viewer (MCP App)

One unified app (`ui://coop/recipe-viewer`, React + `@modelcontextprotocol/ext-apps`,
built to a single `dist/index.html` with vite-plugin-singlefile) replaces the old
search/detail/compare widgets. The invoking tool selects the initial view and the
app then navigates internally, calling the real tools via `callServerTool`:

Only `search_recipes` advertises the viewer (`_meta.ui.resourceUri`); inside the
viewer, cards open detail and **Jämför** opens comparison, both via
`callServerTool(get_recipe|scale_recipe|compare_recipes)` — no separate UI
instances:

| Viewer view | Entered from |
|-------------|--------------|
| Search (query, server-backed filters, sort) | `search_recipes` result |
| Detail (image, rating+votes, times, nutrition, grouped ingredients, portion scaler) | card click → `get_recipe`/`scale_recipe` |
| Comparison table (2–5 recipes picked in search) | **Jämför** → `compare_recipes` |

`get_recipe`, `scale_recipe`, `compare_recipes`, `get_recipe_ingredients` and
all other tools remain ordinary backend tools with no UI metadata.
Branding uses the Coop palette (`#008A14`, `#8EF54F`, `#003D09`, `#38332E`,
`#FBF8F4`, `#EFE9E1`, `#E2D8CA`) and the bundled Coop Sans variable font
(`ui/assets/CoopSansVariableVF.woff2`, inlined by the single-file build).

Build/run: `cd src/coop_mcp/ui && npm ci && npm run build` (Docker does this
automatically). Recipe images require the CSP `resourceDomains` declared on the
UI resource `_meta` (Coop CDNs); upstream `http://` image URLs are normalized
to `https://` in `service.py` (mixed content is blocked in HTTPS iframes).


## Why Use This Server? (Comparison)

| Feature | `mcp_coop_sverige` (This Repo) | Generic Flyer Scrapers (e.g. Tjek/TilbudsTrolden) | Web Scrapers (e.g. Apify) |
| :--- | :---: | :---: | :---: |
| **Recipe Search, Scaling & Comparison** | ✅ Full support + Swedish allergen filters | ❌ | ❌ |
| **Personal Member Offers & Activation** | ✅ (`activate_offer`) | ❌ | ❌ |
| **Coop Shopping Lists (Read/Write)** | ✅ Full CRUD | ❌ | ❌ |
| **Loyalty Bonus & Purchase History** | ✅ | ❌ | ❌ |
| **Store Deals & Aisle Sorting** | ✅ (By store name or ledger ID) | ⚠️ Flyers only | ⚠️ Catalog only |
| **Cost & Hosting** | Free / Self-hosted (Docker) | Free / Local | Paid / Cloud |

