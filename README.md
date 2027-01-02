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

- **Authentication:** every MCP request must send either header `MCP-API-Key: <your-key>` or `Authorization: Bearer <token>` — wrong or missing credentials → `401`. The same personal key works both ways (as `MCP-API-Key` or as a Bearer token). When `OAUTH_INTROSPECTION_URL` is set, Bearer tokens are additionally validated via OAuth introspection (RFC 7662) and the token's `username`/`sub` must match a registered user.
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

You have two authentication options:

**Option A — MCP-API-Key header (simplest):**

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

**Option B — OAuth 2.0 Bearer token:**

The server has a built-in OAuth 2.0 authorization server. Register an OAuth client, run the authorization code flow, and use the resulting access token:

```json
{
  "mcpServers": {
    "coop-sverige": {
      "type": "http",
      "url": "http://localhost:8001/mcp",
      "headers": {
        "Authorization": "Bearer at_coop_..."
      }
    }
  }
}
```

The same `sk_coop_...` API key value works both as `MCP-API-Key` header and as `Authorization: Bearer` token — no separate credential migration is needed.

#### OAuth discovery endpoints

The server exposes standard OAuth/OIDC discovery metadata:

- `GET /.well-known/oauth-authorization-server` — RFC 8414 authorization server metadata
- `GET /.well-known/openid-configuration` — OpenID Connect discovery
- `GET /.well-known/oauth-protected-resource` — RFC 9728 protected resource metadata (points to the built-in auth server)

#### OAuth client registration and authorization code flow

1. **Register a client** — `POST /oauth/register` with `{"client_name": "...", "redirect_uris": ["..."]}` → returns `client_id` and `client_secret`.
2. **Authorize** — Send the user to `GET /oauth/authorize?client_id=...&response_type=code&redirect_uri=...&scope=mcp&state=...`. The user logs in with their username + MCP-API-Key (as password) and is redirected back with an authorization `code`.
3. **Exchange for tokens** — `POST /oauth/token` with `grant_type=authorization_code`, the `code`, `client_id`, and `client_secret` → returns `access_token` (`at_coop_...`) and `refresh_token` (`rt_coop_...`).
4. **Use the token** — Send `Authorization: Bearer <access_token>` on MCP requests.
5. **Refresh** — `POST /oauth/token` with `grant_type=refresh_token` and the `refresh_token` to get a new access token.

Access tokens expire after 1 hour; refresh tokens after 30 days.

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
| `OAUTH_INTROSPECTION_URL` | OAuth 2.0 introspection endpoint (RFC 7662) for Bearer token validation | No |
| `OAUTH_CLIENT_ID` | OAuth client ID for introspection auth | No |
| `OAUTH_CLIENT_SECRET` | OAuth client secret for introspection auth | No |

**Built-in OAuth 2.0 Authorization Server.** The server always runs a built-in OAuth authorization server (no env vars required). Clients can register via `POST /oauth/register`, run the authorization code flow at `/oauth/authorize`, and exchange codes for tokens at `/oauth/token`. OAuth discovery is available at `/.well-known/oauth-authorization-server`, `/.well-known/openid-configuration`, and `/.well-known/oauth-protected-resource`. The same `sk_coop_...` API key works as both `MCP-API-Key` header and `Authorization: Bearer` token.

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
| `get_recipe_categories` | Retrieves recipe categories with optional scope (list/tree) and specific category ID |
| `get_recipe_filters` | Get available recipe filter values |
| `get_loyalty_summary` | Combined balance and tier info |
| `get_shopping_lists` | Returns all shopping lists (regular + smart) |
| `activate_offer` | Activates a personal or store offer |
| `get_associations` | Get user's Coop associations (memberships) |
| `get_voucher_details` | Get voucher/offer details by voucher code |
| `get_article_sustainability` | Get article sustainability info |
| `get_product_promotions` | Get product promotions |
| `get_related_products` | Get related products |
| `get_related_products_multiple` | Get multiple related products |
| `get_store_campaign_page` | Get store campaign page |
| `search_ingredients` | Search ingredients |
| `search_recipes_by_ean` | Search recipes by EAN |
| `autocomplete` | Autocomplete entities |
| `manage_recipe_comment` | Manage recipe comments: get/save/update/delete |
| `manage_favorite_recipe` | Manage favorite recipes: get/add/remove |
| `manage_favorite_store` | Manage favorite stores: get/add/remove |
| `manage_favorite_product` | Manage favorite products: get/add/remove |
| `get_recommendations` | Get product recommendations (grouped/popular/basket/complementary/recent/recent_recipe) |
| `manage_recipe_rating` | Manage recipe ratings: get/my/rate |
| `manage_recipe_in_list` | Manage recipes in shopping lists: add_to_smart/add_to_regular/remove_from_smart |
| `search` | Search Coop entities: products/stores/entities/entities_by_id/pointshop_by_id/pointshop |
| `get_store` | Get store information: info/coordinates/sorting_groups/by_ids/sub_pages |
| `manage_suggested_list` | Manage suggested shopping list: get/save |
| `manage_household` | Manage household: get/add member |
| `get_user_profile` | Retrieves current user's profile data |
| `update_user_profile` | Modifies user profile |
| `get_points_transactions` | Unified transaction history |
| `get_loyalty_details` | Includes points matrix, expiring points, monthly earnings, bonus levels, eligible-for-points, consumption |
| `manage_shopping_list` | Unified CRUD for shopping lists (create/delete/rename) |
| `manage_list_item` | Handles items across list types (add/update/delete/toggle) |
| `get_offers` | Combined personal and store offers |
| `add_offer_to_list` | Unified addition of an offer to any list type |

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
| Server Auth | Built-in OAuth 2.0 authorization server (RFC 6749, RFC 7636, RFC 8414) | High | ✅ |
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
