# Coop Sverige MCP Server (Coop Sweden API)

[![MCP Compatible](https://img.shields.io/badge/MCP-Model%20Context%20Protocol-008A14)](https://modelcontextprotocol.io)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Listed on Best MCP](https://bestmcp.it/badge/github/Esspel/mcp_coop_sverige.svg)](https://bestmcp.it/e-commerce-retail/mcp-coop-sverige/?utm_source=github&utm_medium=web&utm_campaign=badge)
[![Coop Sverige MCP MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/Esspel/mcp_coop_sverige/badges/score.svg)](https://glama.ai/mcp/servers/Esspel/mcp_coop_sverige)

An open-source **Model Context Protocol (MCP) server for Coop Sverige (Coop Sweden)** built with FastMCP. Connect **Claude Desktop, Cursor, ChatGPT, or Windsurf** directly to Coop's Swedish grocery ecosystem to search and scale recipes, manage digital shopping lists (*inköpslistor*), activate personal member offers (*personliga erbjudanden*), check weekly store deals (*butikserbjudanden*), and inspect Coop loyalty bonus points.

## Example Prompts

Once connected, you can ask your AI assistant things like:
- *"Sök efter snabba kycklingrecept på Coop utan nötter och skala om till 6 portioner."*
- *"Vilka personliga erbjudanden har jag på Coop just nu, och vilka kampanjer gäller på Coop Östra Torget Torshälla?"*
- *"Lägg till alla ingredienser för receptet i min inköpslista på Coop."*
- *"Hur många Coop-poäng och vilket bonussaldo har jag?"*

## Authentication — per-user accounts (AAA + CIA)

Unlike the previous version, **there is no shared `COOP_SESSION_COOKIE` or single `MCP_API_KEY`**. Each user creates their own account and gets a personal API key.

Security model (Authentication • Authorization • Accounting; Confidentiality • Integrity • Availability):

- **Authentication:** every MCP request must send header `MCP-API-Key: <your-key>` — wrong or missing key → `401`.
- **Authorization:** your key is PBKDF2-hashed and looked up against your account; only your decrypted Coop cookie is used for Coop API calls. User A can never send User B's cookie to Coop.
- **Confidentiality:** your Coop cookie is **Fernet-encrypted at rest** (`COOP_ENCRYPTION_KEY`) — plaintext exists only in memory during a single request, never in the database.
- **Integrity:** all secret comparisons use `secrets.compare_digest` (constant-time).
- **Availability:** `/healthz` and `/ui` assets remain open; `/register` is rate-limited.

### 1. Create an account

Open `http://<your-server>/register` in a browser:

1. Enter a username.
2. Paste your Coop session cookie `.AspNetCore.Cookies` (from coop.se → DevTools → Application → Cookies → `https://www.coop.se`).
3. Submit → you get a **personal MCP-API-Key** (`sk_coop_…`) shown **once** — save it.

### 2. Connect your MCP client

Add to your MCP client config (e.g. Cursor, Claude Desktop via `mcp-remote`):

```json
{
  "mcpServers": {
    "coop-sverige": {
      "type": "http",
      "url": "http://localhost:8001/mcp",
      "headers": {
        "MCP-API-Key": "sk_coop_din_personliga_nyckel"
      }
    }
  }
}
```

### 3. Update your cookie (when it expires)

Coop session cookies expire/rotate. When you get `401 / Invalid session cookie` from Coop, update it without creating a new account:

- **Web:** `http://<your-server>/update-cookie` — enter your API key + new cookie.
- **MCP tool:** call `update_coop_cookie(new_cookie="…")` from your AI client.

## Quick Start (Docker)

```bash
# 1. Generate an encryption key (required — encrypts cookies at rest):
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# 2. Create .env:
cat > .env <<EOF
COOP_ENCRYPTION_KEY=<the-key-from-above>
MCP_HOST=0.0.0.0
MCP_PORT=8000
MCP_API_PATH=/mcp
EOF

# 3. Build and run:
docker compose build
docker compose up -d
```

The MCP endpoint will be available at `http://localhost:8001/mcp`.  
Open `http://localhost:8001/register` to create your first account.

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
# Existing HTTP (Streamable HTTP) deployment
python -m coop_mcp

# Glama stdio deployment (native stdio protocol)
python -m coop_mcp.stdio
```

Server runs on `0.0.0.0:8000` with MCP endpoint at `/mcp`. Use stdio when Glama's Docker expects the native stdio transport.

## Configuration

## Configuration

| Variable | Description | Required |
|----------|-------------|----------|
| `COOP_ENCRYPTION_KEY` | Fernet key to encrypt Coop cookies at rest (generate with `cryptography`) | **Yes** |
| `COOP_USERS_DB` | Path to SQLite user database (default `~/.coop_mcp/users.db`) | No |
| `MCP_HOST` | Server host (default: `0.0.0.0`) | No |
| `MCP_PORT` | Server port (default: `8000`) | No |
| `MCP_API_PATH` | MCP endpoint path (default: `/mcp`) | No |

**Note:** Coop subscription keys are handled internally by the `coop-api` library based on the API endpoint being called. No `COOP_SUBSCRIPTION_KEY` configuration is needed.

## MCP Tools

All MCP tools exposed by the server:

| Tool | Description |
|------|-------------|
| `update_coop_cookie` | Update the authenticated user session cookie |
| `search_recipes` | Search Coop recipes with filters |
| `get_recipe` | Get full recipe details |
| `get_recipe_ingredients` | Get structured recipe ingredients |
| `scale_recipe` | Scale recipe ingredients to different servings |
| `compare_recipes` | Compare multiple recipes side by side |
| `get_recipe_categories` | Get available recipe categories |
| `get_recipe_filters` | Get available recipe filter values |
| `get_loyalty_balance` | Get current bonus balance |
| `get_loyalty_summary` | Get loyalty summary with tier info |
| `get_loyalty_bonus_levels` | Get bonus-progress levels |
| `get_shopping_lists` | List all shopping lists |
| `create_shopping_list` | Create a new shopping list |
| `delete_shopping_list` | Delete a shopping list |
| `add_shopping_list_item` | Add item to shopping list |
| `update_shopping_list_item` | Update item in shopping list |
| `delete_shopping_list_item` | Delete item from shopping list |
| `toggle_shopping_list_item` | Toggle item checked status |
| `execute_shopping_list_actions` | Execute multiple shopping list actions at once |
| `add_offer_to_shopping_list` | Add personal offer to shopping list |
| `get_personal_offers` | Get personal (member-targeted) offers |
| `activate_offer` | Activate a personal offer |
| `get_favorite_stores` | Get user favorite stores |
| `get_stores_by_coordinates` | Find stores near coordinates |
| `get_store_info` | Get detailed store information |
| `get_sorting_groups` | Get store sorting groups with deals |
| `get_store_offers` | Get store campaigns and deals |
| `global_search` | Search products, stores, recipes, articles, pointshop |
| `get_purchase_history` | Get purchase history |
| `get_household` | Get household data |
| `get_associations` | Get associations |
| `get_eligible_for_points` | Get eligible-for-points info |
| `get_points_matrix` | Get points matrix |
| `get_expiring_points` | Get expiring points |
| `get_monthly_earnings` | Get monthly earnings |
| `get_previous_summary` | Get previous summary |
| `get_timeline_summary` | Get timeline summary |
| `get_consumption` | Get consumption |
| `get_consumption_peer` | Get consumption peer data |
| `get_health_summary` | Get health summary |
| `get_voucher_details` | Get voucher details |
| `get_point_transactions` | Get point transactions |
| `get_point_withdrawals` | Get point withdrawals |
| `get_bonus_transactions` | Get bonus transactions |
| `purchase_offer` | Purchase an offer |
| `add_household_member` | Add household member |
| `get_connected_cards` | Get connected cards |
| `add_connected_card` | Add connected card |
| `delete_connected_card` | Delete connected card |
| `get_profile` | Get user profile |
| `create_default_profile` | Create default profile |
| `update_profile` | Update profile |
| `get_favorite_products` | Get favorite products |
| `add_favorite_product` | Add favorite product |
| `remove_favorite_product` | Remove favorite product |
| `get_customer_data` | Get customer data |
| `get_current_user` | Get current user |
| `get_smart_shopping_lists` | Get smart shopping lists |
| `get_smart_shopping_list` | Get a smart shopping list |
| `get_suggested_list` | Get suggested list |
| `save_suggested_list` | Save suggested list |
| `search_ingredients` | Search ingredients |
| `get_grouped_recommendations` | Get grouped recommendations |
| `rename_smart_shopping_list` | Rename smart shopping list |
| `add_recipe_to_smart_list` | Add recipe to smart list |
| `add_recipe_to_shopping_list` | Add recipe ingredients to a regular list |
| `remove_recipe_from_smart_list` | Remove recipe from smart list |
| `get_stores_by_ids` | Get stores by IDs |
| `add_favorite_store` | Add favorite store |
| `remove_favorite_store` | Remove favorite store |
| `get_store_sub_pages` | Get store sub-pages |
| `get_store_campaign_page` | Get store campaign page |
| `search_products` | Search products |
| `search_stores_query` | Search stores by query |
| `search_entities` | Search entities |
| `search_entities_by_attribute` | Search entities by attribute |
| `search_entities_by_id` | Search entities by ID |
| `search_pointshop_by_id` | Search pointshop by ID |
| `search_pointshop` | Search pointshop |
| `autocomplete` | Autocomplete entities |
| `get_related_products` | Get related products |
| `get_related_products_multiple` | Get multiple related products |
| `get_product_promotions` | Get product promotions |
| `get_popular_recommendations` | Get popular recommendations |
| `get_basket_recommendations` | Get basket recommendations |
| `get_complementary_recommendations` | Get complementary recommendations |
| `get_recent_recommendations` | Get recent recommendations |
| `get_recent_recipe_recommendations` | Get recent recipe recommendations |
| `get_article_sustainability` | Get article sustainability info |
| `get_recipe_rating` | Get recipe rating |
| `get_my_recipe_rating` | Get my recipe rating |
| `rate_recipe` | Rate a recipe |
| `get_recipe_comments` | Get recipe comments |
| `save_recipe_comment` | Save recipe comment |
| `get_favorite_recipes` | Get favorite recipes |
| `save_favorite_recipe` | Save favorite recipe |
| `remove_favorite_recipe` | Remove favorite recipe |
| `get_recipe_category_list` | Get recipe category list |
| `get_recipe_categories_by_id` | Get recipe categories by ID |
| `search_recipes_by_ean` | Search recipes by EAN |

**Note:** Tools marked "require Coop cookie" need your Coop session cookie — set it at registration (`/register`) or update it (`/update-cookie` or `update_coop_cookie`). Public tools (recipes, stores, global search) work without a cookie.

## Filter Semantics (Recipe Search)

Upstream Coop search supports only `query` + `category` server-side; all other filters are applied client-side — but over **all fetched pages** (upstream `results.count` paginated via skip/take, deduped by id), not just the first page. Unless `count_is_partial`/`pagination_complete` says otherwise, filtering covers the complete result set for the query/category.

- **ingredients**: OR — recipe contains at least one listed ingredient
- **category / meal_type / difficulty / special_diet**: matched against the recipe's flat `categories` list; OR within a group, AND across groups
- **must**: AND — all `{field, value}` conditions must match
- **should**: OR — at least one must match (excludes none-matching)
- **must_not**: NOT — matches are removed and reported in `exclusion_matches`
- **exclude_ids**: hide already-shown recipe ids
- **sort_by**: `rating` | `cooking_time` | `name` | `relevance`, plus optional `sort_direction` (`asc`/`desc`)
- **Response**: `upstream_total`, `returned_count`, `filtered_count`, `count_is_partial`

## Recipe Viewer (MCP App)

One unified app (`ui://coop/recipe-viewer`, React + `@modelcontextprotocol/ext-apps`) replaces the old search/detail/compare widgets.

## Producing safely for external users

If you expose this server to external users:

1. **Terminate TLS** in front (reverse proxy, e.g. Nginx/Cloudflare) — cookies and API keys travel in cleartext over HTTP otherwise.
2. **Keep `COOP_ENCRYPTION_KEY` secret** — anyone with it can decrypt stored cookies.
3. **Rotate `COOP_ENCRYPTION_KEY` only with care** — existing encrypted cookies become unreadable (users must re-register/update cookie).
4. The database lives at `~/.coop_mcp/users.db` (or `COOP_USERS_DB`) — back it up if you care about accounts.

## Security Checklist Compliance (SlowMist MCP Security Checklist)

| Category | Item | Priority | Status |
|----------|------|----------|--------|
| Server Auth | Per-user API key auth (`MCP-API-Key`) | High | ✅ |
| Server Auth | PBKDF2-hashed keys, never stored plaintext | High | ✅ |
| Server Auth | Constant-time key comparison | High | ✅ |
| Data Security | Coop cookies Fernet-encrypted at rest | High | ✅ |
| Data Security | Cookie plaintext only in memory per request | High | ✅ |
| Data Security | Per-user session isolation (contextvars) | High | ✅ |
| Data Security | Per-user `CoopAsyncClient` (no shared client) | High | ✅ |
| API Security | Input validation on all tool params | High | ✅ |
| API Security | Rate limiting on MCP endpoint (per IP) | Medium | ✅ |
| API Security | Rate limiting on register/update-cookie | Medium | ✅ |
| API Security | Output sanitization (script/event-handler stripping) | Medium | ✅ |
| Error Handling | Generic client errors, internals logged server-side | Medium | ✅ |
| Error Handling | No stack traces/paths/cookies leaked to clients | Medium | ✅ |
| Logging | Audit log (register, cookie update) | Medium | ✅ |
| Logging | Sanitized log rendering (`_log_safe`) | Medium | ✅ |
| Deployment | Docker runs as non-root user | High | ✅ |
| Deployment | Coop API dependency pinned to exact git commit | High | ✅ |
| Web Security | CSRF double-submit tokens on forms | Medium | ✅ |
| Web Security | Secure headers (X-Frame-Options, CSP, etc.) | Medium | ✅ |
| Web Security | TLS termination required for production | High | ⚠️ (operator) |

### Cookie rotation (when your Coop session expires)

Use `update_coop_cookie(new_cookie="…")` from your AI client, or open `/update-cookie` in a browser and enter your API key + new cookie. No need to re-register.

### API key rotation

API keys are displayed once at registration. If you lose or suspect compromise of your key, create a new account at `/register` — there is no key recovery by design (the hash is one-way).

### Operational security for server operators

- **TLS termination** is mandatory when exposing the server externally — API keys and cookies travel in cleartext over HTTP.
- **`COOP_ENCRYPTION_KEY`** must be kept secret and backed up; losing it makes all stored cookies undecryptable.
- **`COOP_USERS_DB`** (`~/.coop_mcp/users.db` by default) contains account records and audit logs — back it up and restrict filesystem access.
- **Anomaly detection / alerting** is not built-in; operate the server behind your own monitoring if you expose it to external users.
