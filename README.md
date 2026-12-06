# Coop Sverige MCP Server

A Model Context Protocol (MCP) server that provides tools for searching, fetching, scaling, and comparing Coop Sverige recipes.

## Overview

This server wraps the Coop API and exposes comprehensive MCP tools for recipe management:

| Tool | Swedish | Description |
|------|---------|-------------|
| `search_recipes` | Sök recept | Search recipes by query, ingredients, category, meal type, difficulty, max time, rating, special diet |
| `get_recipe` | Hämta recept | Get full recipe details (ingredients, instructions, nutrition, times) |
| `get_recipe_ingredients` | Hämta receptingredienser | Get structured ingredients with optional scaling |
| `scale_recipe` | Skalera recept | Scale ingredients to different serving sizes |
| `compare_recipes` | Jämför recept | Compare multiple recipes side by side with detailed differences |
| `get_recipe_categories` | Hämta receptkategorier | Get all available recipe categories |
| `get_recipe_filters` | Hämta receptfilter | Get all available filter values and metadata |

## Key Features

- **Unified Data Model**: All tools use a single normalized recipe model (`_normalize_detail_response`) ensuring consistent data across `get_recipe`, `get_recipe_ingredients`, `scale_recipe`, and `compare_recipes`.
- **Robust Ingredient Parsing**: Handles Swedish formats (fractions like "1/2", "3 1/2", decimal commas, ranges, parentheses) with structured output.
- **Complete Comparison**: `compare_recipes` returns servings, prep/cook times, ratings, nutrition, and a detailed comparison summary highlighting common properties and differences.
- **Comprehensive Search**: All Coop API filters supported with clear distinction between API-applied and locally-applied filters.
- **Consistent Error Handling**: All tools validate inputs before API calls and return structured error responses without exposing tracebacks.

## Running the Server

### Docker (Only Supported Way)

```bash
docker compose build
docker compose up -d
```

**Port Configuration:**
- **External (host) port**: `8001` — Connect clients to `http://localhost:8001/mcp`
- **Internal (container) port**: `8000` — The server listens on `0.0.0.0:8000` inside the container (fixed, do not change)
- Docker compose maps `8001:8000` (host:container)

### Configuration

Environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `COOP_SUBSCRIPTION_KEY` | *(required)* | Coop API subscription key (public key, same for everyone) |
| `MCP_API_KEY` | *(optional)* | Optional API key for MCP endpoint authentication (header: `MCP-API-Key`) |

**Note:** `MCP_HOST` and `MCP_PORT` are fixed inside the container (`0.0.0.0:8000`) and should not be changed.

### Health Check

Health endpoint available at `http://localhost:8001/healthz` (external) / `http://localhost:8000/healthz` (internal).

## MCP Client Usage

### Connecting to the Server

The server exposes a Streamable HTTP MCP endpoint at `/mcp`:

```bash
# Example using claude
claude config set coop http://localhost:8001/mcp
```

### Tool Arguments

#### `search_recipes(query, ingredients, category, meal_type, difficulty, max_time_minutes, min_rating, special_diet, limit, sort_by)`

```json
{
  "query": "köttbullar",
  "ingredients": ["ägg", "mjöl"],
  "category": "Middag",
  "meal_type": "Middag",
  "difficulty": "Enkel",
  "max_time_minutes": 30,
  "min_rating": 4.0,
  "special_diet": ["Vegetariskt"],
  "limit": 10,
  "sort_by": "rating"
}
```

All parameters are optional except that at least one filter should be provided. Query is limited to 200 characters. limit defaults to 10, max 50.

**Filter Semantics:**
- **Must (AND)**: All conditions must match — `must` parameter (advanced)
- **Should (OR)**: At least one condition must match — `should` parameter (advanced)  
- **MustNot (EXCLUDE)**: Conditions must NOT match — `must_not` parameter (advanced)
- **Ingredients**: OR semantics — recipe must contain at least one listed ingredient
- **Category / Meal Type / Difficulty / Special Diet**: Combined with OR within same attribute, AND across different attributes

Returns structured search results with filtered recipes.

#### `get_recipe(recipe_id, url)`

```json
{
  "recipe_id": 5092794,
  "url": "https://www.coop.se/recept/kottbullar/"
}
```

Provide either `recipe_id` (from search results) or `url`, or both.

Returns full recipe with structured ingredients, instructions, nutrition, times, and metadata.

#### `get_recipe_ingredients(recipe_id, url, servings)`

```json
{
  "recipe_id": 5092794,
  "servings": 6
}
```

Returns structured ingredients. If `servings` provided, ingredients are scaled to that amount.

#### `scale_recipe(recipe_id, url, servings)`

```json
{
  "recipe_id": 5092794,
  "servings": 8
}
```

Scale recipe ingredients to different serving count. Returns scaled recipe with updated ingredients.

#### `compare_recipes(recipe_ids, urls)`

```json
{
  "recipe_ids": [5092794, 2769743],
  "urls": ["https://www.coop.se/recept/kottbullar/"]
}
```

- Provide `recipe_ids` (from search results) or `urls`, or both
- Minimum 2 recipes required, max 5

Returns comparison with:
- Per-recipe data: name, servings, cook_time, prep_time, rating, nutrition, ingredients
- Comparison summary: common properties across all recipes, and differences per-property per-recipe

#### `get_recipe_categories()`

Returns all available recipe categories from Coop API.

#### `get_recipe_filters()`

Returns all available filter values and metadata from Coop API facets (categories, meal types, difficulties, special diets, ingredients, cooking methods, occasions, world cuisines, vegetarian types).

## Filter Semantics (Important)

The search filters use different logical semantics depending on the filter type:

| Filter | Semantics | Applied By |
|--------|-----------|------------|
| `ingredients` | **OR** — at least one ingredient must match | Local (post-API) |
| `category` | **OR** within attribute | Coop API |
| `meal_type` | **OR** within attribute | Coop API |
| `difficulty` | **OR** within attribute | Coop API |
| `special_diet` | **OR** within attribute | Coop API |
| `must` (advanced) | **AND** — all conditions must match | Local (post-API) |
| `should` (advanced) | **OR** — at least one must match (excludes none-matching) | Local (post-API) |
| `must_not` (advanced) | **NOT** — exclude matches | Local (post-API) |

**Note:** Category, meal_type, difficulty, and special_diet all use the same `categories` attribute in the Coop API. The server groups these values together with OR semantics before sending to the API, so `category="Middag"` AND `meal_type="Frukost"` becomes `categories: ["Middag", "Frukost"]` (OR), not AND.

## Architecture

### Project Structure

```
src/coop_mcp/
├── __init__.py
├── config.py           # Configuration constants & runtime Config
├── coop_api.py         # HTTP client for Coop APIs (search + detail)
├── jsonld_parser.py    # Legacy HTML/JSON-LD parsing (fallback)
├── mcp_server.py       # MCP tool definitions
├── main.py             # Entry point, builds Starlette app
├── scaling.py          # Ingredient quantity scaling logic
├── security.py         # URL allowlist and API-key middleware
└── service.py          # Business logic layer (normalization, caching)
```

### Data Flow

```
MCP Client
    │
    ▼
Starlette App (main.py) ──► /mcp (Streamable HTTP)
    │
    ▼
FastMCP Server (mcp_server.py)
    │
    ├── search_recipes ──► service.search_recipes ──► CoopAPIClient.search (API + local filters)
    ├── get_recipe ──► service.get_recipe ──► CoopAPIClient.get_recipe (API)
    ├── scale_recipe ──► service.scale_recipe ──► scaling.scale_ingredients
    ├── compare_recipes ──► service.compare_recipes
    └── get_recipe_* ──► service layer
```

### API Integration

- **Search API**: `https://external.api.coop.se/personalization/search/recipes` (POST)
- **Recipe Detail API**: `https://proxy.api.coop.se/external/recipe/v1/recipes/{id}` (GET)
- Both use the same `COOP_SUBSCRIPTION_KEY` (Ocp-Apim-Subscription-Key header)
- Retry logic with exponential backoff for 429/5xx errors
- Request timeout: 15s

## Development

### Install

```bash
pip install -e .[dev]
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

## Home Assistant Integration Parity

This MCP server provides equivalent functionality to the [Home Assistant Coop integration](https://github.com/home-assistant/core/tree/dev/homeassistant/components/coop):

| Feature | Home Assistant | This MCP Server |
|---------|----------------|-----------------|
| Recipe search | ✅ | ✅ `search_recipes` |
| Recipe details | ✅ | ✅ `get_recipe` |
| Structured ingredients | ✅ | ✅ `get_recipe_ingredients` |
| Ingredient scaling | ✅ | ✅ `scale_recipe` |
| Recipe comparison | ❌ | ✅ `compare_recipes` |
| Categories/filters | ✅ | ✅ `get_recipe_categories` / `get_recipe_filters` |

**Additional MCP Server Features:**
- `compare_recipes` — side-by-side recipe comparison with differences highlighted
- Structured error responses without tracebacks
- Unified normalized data model across all tools
- Advanced filter semantics (must/should/must_not) beyond basic HA filters