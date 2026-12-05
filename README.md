# Coop Recept MCP Server

A Model Context Protocol (MCP) server that provides tools for searching,
fetching, scaling, and comparing Coop Sverige recipes.

## Overview

This server wraps the Coop API and exposes six MCP tools:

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
- **Robust Ingredient Parsing**: Handles Swedish formats (fractions, decimals, ranges, prefixes like "ca"), structured Coop API objects, and ingredients without quantities.
- **Smart Zero-Quantity Handling**: Ingredients with quantity 0 (e.g., "smör 0.0" for "smör eller olja till stekning") are treated as non-scalable.
- **Complete Comparison**: `compare_recipes` now returns servings, prep/cook times, ratings, nutrition, and a detailed comparison summary highlighting common properties and differences.
- **Comprehensive Search**: All Coop API filters supported with clear distinction between API-applied and locally-applied filters.
- **Consistent Error Handling**: All tools validate inputs before API calls and return structured error responses without exposing tracebacks.

## Setup

1. **Get a Coop API subscription key** from the [Coop Developer Portal](https://developer.coop.se).

2. **Set the environment variable**:

   ```bash
   export COOP_SUBSCRIPTION_KEY="your-key-here"
   ```

   Or, create a `.env` file:

   ```
   COOP_SUBSCRIPTION_KEY=your-key-here
   ```

3. **Install dependencies**:

   ```bash
   pip install -e .
   ```

## Running the Server

### Direct execution

```bash
python -m coop_mcp.main
```

### With uvicorn

```bash
uvicorn coop_mcp.main:app --host 0.0.0.0 --port 8000
```

### Configuration

Environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `COOP_SUBSCRIPTION_KEY` | (required) | Coop API subscription key |
| `MCP_API_KEY` | - | Optional API key for MCP endpoint authentication |
| `MCP_HOST` | `0.0.0.0` | Host to bind to |
| `MCP_PORT` | `8000` | Port to listen on |
| `MCP_API_PATH` | `/mcp` | Path to the MCP HTTP endpoint |

## MCP Client Usage

### Connecting to the Server

The server exposes a Streamable HTTP MCP endpoint at `/mcp`:

```bash
# Example using claude
claude config set coop http://localhost:8000/mcp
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

Returns structured search results with filtered recipes.

#### `get_recipe_ingredients(recipe_id, url, target_servings)`

```json
{
  "recipe_id": 5092794,
  "target_servings": 6
}
```

- `recipe_id` or `url` is required
- `target_servings` scales quantities proportionally

Returns recipe with original and scaled ingredient quantities.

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

Returns all available filter values: categories, meal types, difficulties, special diets, ingredients, and more.

Returns comparison of multiple recipes.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    MCP Client (Claude)                      │
│                         │                                   │
│  ┌──────────────────────┼──────────────────────┐          │
│  │     search_recipes   │   get_recipe        │          │
│  │   scale_recipe       │  compare_recipes    │          │
│  └──────────────────────┴──────────────────────┘          │
│                         │                                   │
│                         ▼                                   │
│              ┌──────────────────────┐                       │
│              │  service.py        │                       │
│              │  (business logic)  │                       │
│              └──────────────────────┘                       │
│                         │                                   │
│            ┌────────────┼────────────┐                       │
│            │                          │                       │
│            ▼                          ▼                       │
│  ┌──────────────────┐      ┌──────────────────┐             │
│  │  coop_api.py     │      │ jsonld_parser.py │             │
│  │  (search API)    │      │ (legacy fallback)│             │
│  └──────────────────┘      └──────────────────┘             │
│            │                          │                       │
│            ▼                          │                       │
│  ┌───────────────────────────────────┘                       │
│  │         proxy.api.coop.se (recipe detail API)             │
└───────────────────────────────────────────────────────────────┘
```

### Data Flow

1. **Search**: Calls `proxy.api.coop.se/personalization/search/recipes` to find recipes.
   - The search API returns relative URLs (`/recept/...`), a numeric `id`, and limited info.
   - The `id` field IS the `externalId` for the detail API.

2. **Get Recipe**: Uses `proxy.api.coop.se/external/recipe/recipes/{id}` for full details
   (via the `id` from search results). Falls back to HTML scraping if no ID is available.

3. **Scale Recipe**: Fetches full recipe, then applies portion scaling to ingredient quantities.

4. **Compare Recipes**: Fetches multiple recipes and extracts comparable fields.

## Development

### Running Tests

```bash
pytest tests/
```

### Project Structure

```
src/coop_mcp/
├── __init__.py
├── config.py           # Configuration constants
├── coop_api.py         # HTTP client for Coop APIs
├── jsonld_parser.py    # Legacy HTML/JSON-LD parsing (fallback)
├── mcp_server.py       # MCP tool definitions
├── main.py             # Entry point, builds Starlette app
├── scaling.py          # Ingredient quantity scaling logic
├── security.py         # URL allowlist and API-key middleware
└── service.py          # Business logic layer
```

## Security

- **URL Allowlist**: Only `coop.se` and `coopen.se` domains are allowed for recipe pages.
- **DNS Rebinding Protection**: Disabled for LAN access (Docker port mapping).
- **Optional API Key**: Middleware can require an `MCP-API-Key` header.

## License

MIT License