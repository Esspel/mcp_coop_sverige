# Coop Recept MCP Server

A Model Context Protocol (MCP) server that provides tools for searching,
fetching, scaling, and comparing Coop Sverige recipes.

## Overview

This server wraps the Coop API and exposes four MCP tools:

| Tool | Swedish | Description |
|------|---------|-------------|
| `search_recipes` | - | Search recipes by query, ingredients, or category |
| `get_recipe` | Hämta recept | Get full recipe details |
| `scale_recipe` | Skalera recept | Scale ingredients to different serving sizes |
| `compare_recipes` | Jämför recept | Compare multiple recipes side by side |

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

#### `search_recipes(query, ingredients, category, limit)`

```json
{
  "query": "köttbullar",
  "ingredients": ["ägg", "mjöl"],
  "category": "Middag",
  "limit": 10
}
```

Returns:

```json
{
  "total": 1234,
  "returned": 10,
  "items": [
    {
      "id": 5092794,
      "name": "Köttbullar",
      "description": "Popular Swedish meatballs...",
      "url": "https://www.coop.se/recept/kottbullar/",
      "image": "https://res.cloudinary.com/...",
      "rating": 4.7,
      "servings": 4,
      "categories": ["Middag", "Svensk"]
    }
  ],
  "categories": ["Middag", "Frukost", ...]
}
```

**Note:** The `id` field from search results is used as the recipe identifier for all other tools. This matches the `externalId` used by Coop's detail API.

#### `get_recipe(recipe_id, url)` (returns full recipe)

```json
{
  "recipe_id": 5092794,
  "url": "https://www.coop.se/recept/kottbullar/"
}
```

Returns full recipe with:

- `id`, `name`, `description`, `url`, `image`
- `ingredients`: `[{name, quantity, unit}, ...]`
- `instructions`: `[step1, step2, ...]`
- `prep_time`, `cook_time`, `total_time`
- Nutritional values (`protein_gram`, `carb_gram`, `fat_gram`)

#### `scale_recipe(servings, recipe_id, url)`

```json
{
  "servings": 6,
  "recipe_id": 5092794
}
```

Returns scaled ingredients with adjusted quantities.

#### `compare_recipes(recipe_ids, urls)`

```json
{
  "recipe_ids": [5092794, 2769743]
}
```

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