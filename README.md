# Coop Sverige MCP Server

A Model Context Protocol (MCP) server that provides tools for searching, fetching, scaling, and comparing Coop Sverige recipes.

## Overview

This server wraps the Coop API and exposes tools for recipe management.

## Running the Server

```bash
docker compose build
docker compose up -d
```

This is the recommended way to run the server. The MCP endpoint will be available at `http://localhost:8001/mcp`.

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

Server runs on `0.0.0.0:8000` with MCP endpoint at `/mcp`.

## MCP Tools

| Tool | Swedish | Description |
|------|---------|-------------|
| `search_recipes` | Sök recept | Search recipes |
| `get_recipe` | Hämta recept | Get full recipe details |
| `get_recipe_ingredients` | Hämta receptingredienser | Get structured ingredients |
| `scale_recipe` | Skalera recept | Scale ingredients |
| `compare_recipes` | Jämför recept | Compare recipes |
| `get_recipe_categories` | Hämta receptkategorier | Get categories |
| `get_recipe_filters` | Hämta receptfilter | Get filter values |

## Filter Semantics

- **ingredients**: OR — recipe must contain at least one listed ingredient
- **category / meal_type / difficulty / special_diet**: Combined with OR within same attribute, AND across different attributes
- **must**: AND — all conditions must match
- **should**: OR — at least one must match (excludes none-matching)
- **must_not**: NOT — exclude matches

## License

MIT License.