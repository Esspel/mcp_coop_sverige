# Coop Recept MCP Server — Design Spec

## 1. Purpose and scope

Build a standalone MCP server (Python, official MCP SDK `mcp<2` with FastMCP)
that exposes four tools for Coop Sveriges recipe search, recipe details
(JSON-LD based), category listing, and portion scaling. It runs in Docker
(Streamable HTTP at `/mcp`) behind the existing Nginx Proxy Manager on
`egnellsvag5.se`, with the subdomain `mcp.egnellsvag5.se`.

Authoritative requirements are the task text; this spec only records the
decisions needed to implement.

## 2. Architecture

```
compose.yaml
  docker container mcp-coop (python:3.12-slim, non-root)
  port 8000 (internal), reverse proxied by NPM to mcp.egnellsvag5.se
src/
  coop_api.py       Coop search API client (POST, subscription key header,
                     retries, timeouts, facets/categories, query + filters)
  jsonld_parser.py  Recipe page fetch + JSON-LD parse (BeautifulSoup),
                     domain-restricted URL allow-list, Recipe object,
                     HowToSection/HowToStep, ingredients, yield, author,
                     publisher, images, nutrition, times
  scaling.py       Portion scaling (original + scaled ingredient list,
                     non-scalable handling, missing servings => no scaling)
  mcp_server.py     FastMCP server: tools search_recipes, get_recipe,
                     get_recipe_categories, scale_recipe; input validation,
                     bounded responses; optional MCP-API-Key middleware
  health.py        /healthz route
tests/              unit tests with mocked HTTP, HTML fixtures,
                   one manual integration test gated on COOP key env
```

Separation: API client ↔ JSON-LD parser ↔ scaling ↔ MCP server. No other
cross-imports.

## 3. Coop API client

- Endpoint: `https://external.api.coop.se/personalization/search/recipes?api-version=v1&direct=false`
- POST, JSON body per task. Headers: `Content-Type: application/json`,
  `Accept: application/json`, `Ocp-Apim-Subscription-Key: $COOP_SUBSCRIPTION_KEY`.
- Missing key → clear error at call time (tests: missing subscription key).
- HTTP 401 / other errors → raise typed `CoopAPIError` (tests for 401 etc.).
- Bounded retries (e.g. 2 retries, exponential backoff) and timeout (e.g. 15s).
- `query` → `query` in body; `categories` → `filters` with `attributeName: categories`, values from request (never a hardcoded list).
- Response: `results.count` (may exceed len(items)) and `results.items`, `results.facets`.
- Categories from facets (distinct).

## 4. JSON-LD parser

- Fetch recipe page using `url` from search result; allow only Coop domains
  (allow-list: `coopen.se`, `coop.se` and subdomains) — reject others
  (test: illegal URL).
- Relative URLs resolved.
- Parse `<script type="application/ld+json">` via BeautifulSoup (json.loads).
- Collect nodes: single dict, list of dicts, `@graph` lists (flatten recursively).
- Select node(s) with `@type == "Recipe"` (string or list).
- Extract: name, recipeIngredient (full amounts from JSON-LD, not API `ingredients`),
  recipeInstructions (HowToStep text; HowToSection ordering), recipeYield (servings),
  author (name/jobTitle), publisher (name), image(s), nutrition, cooking time,
  preparation time, total time, oven temperature, keywords; missing fields → absent.
- Never crash on incomplete JSON-LD.

## 5. Scaling

- `scale_recipe(recipe, servings)`:
  - original servings from recipe yield/recipeYield; if missing, return original
    ingredients unchanged (no scaling attempt).
  - target servings must be positive int.
  - factor = target / original.
  - Parse quantity prefix from ingredient text: decimal (`0,5`, `1.5`), fraction (`1/2`), mixed (`3 1/2`), with optional unit attached (e.g. "6 dl", "1/2 tsk"). Unparseable → keep original text and mark `scalable: false`.
  - Only numeric amounts scaled; units and rest of text unchanged.
- Return: original list, scaled list (original text + new quantity text), original servings, target servings.

## 6. MCP tools

- `search_recipes(query?, categories?, limit?)` → total count (API), returned
  count, items (id, name, description, url, image, rating, cooking time,
  servings, categories), available category facets.
- `get_recipe(recipe_id or verified URL)` → full recipe (name, description,
  author, publisher, ingredients, instructions, servings, times, nutrition,
  images, url) via search then detail fetch; URL must be verified against
  Coop domains.
- `get_recipe_categories` → categories from facets, deduped.
- `scale_recipe(recipe_id, servings)` → original servings, target servings,
  original ingredients, scaled ingredients.
- Parameter validation (types, ranges: limit 1..100, servings positive).
- Response size bounded (e.g. limit ≤ 50, items pruned to fit budget).

## 7. Auth / security

- `COOP_SUBSCRIPTION_KEY` and `MCP_API_KEY` via env only (`.env.example`,
  `.gitignore` includes `.env`).
- MCP endpoint optional API key: if `MCP_API_KEY` set, require header
  `MCP-API-Key` (simple Starlette middleware on the streamable HTTP app);
  if unset, endpoint is open (documented consequence).
- Log: structured stdout logs; no cookies/tokens/keys in logs.

## 8. Tests

- Mocked HTTP for Coop client (search, 401, missing key, retries).
- HTML fixtures for JSON-LD: single object, list, `@graph`, multiple objects,
  HowToSection, missing ingredients/servings.
- Scaling: whole, fraction, mixed fraction, comma/decimal, non-numeric.
- Invalid parameters, illegal URLs.
- Manual integration test (marked, requires COOP_SUBSCRIPTION_KEY).

## 9. Docs & deployment

- README: architecture, installation (incl. Docker VM section), config,
  start/stop, log inspection, healthcheck, Nginx Proxy Manager setup,
  DNS for mcp.egnellsvag5.se, ChatGPT plugin connection, tool examples,
  troubleshooting.
- Plugin: name "Coop Recept", Swedish description, no secrets; connection
  instructions; skill content included in README and plugin folder.
