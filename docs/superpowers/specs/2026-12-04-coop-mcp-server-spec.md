# Spec: Coop MCP Server och ChatGPT Plugin

**Date:** 2026-12-04  
**Status:** Approved for Implementation  
**Author:** Claude Code  

## 1. Executive Summary

This document specifies the complete implementation of:
1. A Coop MCP server exposing recipe search, retrieval, scaling, and comparison tools
2. A private ChatGPT plugin connecting to the MCP server via Streamable HTTP

## 2. Architecture

### 2.1 System Components

```
┌─────────────────┐     MCP/HTTP     ┌─────────────────┐
│  ChatGPT Plugin │ ◄────────────────► │  MCP Server     │
└─────────────────┘                    │  (Starlette)    │
                                       └────────┬────────┘
                                                │
                                        ┌───────┼───────┐
                                        │       │       │
                              ┌─────────▼─┐ ┌───▼────┐ ┌──▼──────┐
                              │ CoopAPI   │ │ Scaling│ │ JSON-LD │
                              │ Client    │ │ Module │ │ Parser  │
                              └───────────┘ └────────┘ └─────────┘
                                        │       │       │
                                        └──┬────┘       │
                                           │            │
                                ┌──────────▼────────────▼────────────┐
                                │         External Services           │
                                │  • Coop Search API (REST)         │
                                │  • Coop Recipe Pages (HTML)       │
                                └────────────────────────────────────┘
```

### 2.2 Data Flow

```
search_recipes() → CoopAPI.search() → JSON Result
get_recipe(url) → fetch_recipe_page() → parse_recipe_json_ld() → Recipe
scale_recipe() → get_recipe() → scale_ingredients()
compare_recipes() → get_recipe() × N → compare
```

## 3. API Specification

### 3.1 CoopAPI Client

**Class:** `CoopAPIClient`

```python
def search(
    query: str | None = None,
    ingredients: list[str] | None = None,
    category: str | None = None,
    limit: int | None = None,
    sort_by: str | None = None
) -> dict[str, Any]
```

**Parameters:**
- `query`: Free text search term (max 200 chars)
- `ingredients`: List of ingredient names to filter by
- `category`: Recipe category name
- `limit`: Maximum results (default 10, max 50)
- `sort_by`: Not supported by Coop API (reserved for future)

**Returns:**
```json
{
  "results": {
    "count": 100,
    "items": [...],
    "facets": [{"values": [{"name": "Cat1"}, ...]}]
  }
}
```

### 3.2 JSON-LD Parser

**Function:** `parse_recipe_json_ld(html: str) -> list[dict]`

**Returns normalized Recipe:**
```json
{
  "name": string,
  "servings": int | null,
  "ingredients": list[str],
  "instructions": list[str],
  "image": string | list[str] | null,
  "description": string | null,
  "author": object | null,
  "publisher": object | null,
  "totalTime": int (minutes) | null,
  "prepTime": int (minutes) | null,
  "cookTime": int (minutes) | null,
  "cookDifficulty": string | null,
  "datePublished": string | null,
  "nutritionInformation": object | null,
  "recipeCategory": string | null,
  "keywords": string | null,
  "url": string (if provided)
}
```

### 3.3 MCP Tools

#### search_recipes

```python
@mcp.tool()
def search_recipes(
    query: str | None = None,
    ingredients: list[str] | None = None,
    category: str | None = None,
    limit: int = 10,
    sort_by: str | None = None
) -> dict[str, Any]
```

**Parameters:**
- `query` (optional): Search text
- `ingredients` (optional): Filter by ingredient names
- `category` (optional): Filter by category name
- `limit` (optional): Max results, default 10, max 50
- `sort_by` (optional): Currently not used by Coop API

**Returns:**
```json
{
  "total": 100,
  "returned": 10,
  "items": [
    {
      "id": "abc123",
      "name": "Pannkakor",
      "description": "Lektorisk beskrivning",
      "url": "https://www.coop.se/recept/pannkakor",
      "image": "https://...",
      "rating": 4.7,
      "cooking_time": "PT15M",
      "servings": 4,
      "categories": ["Frukost"]
    }
  ],
  "categories": ["Frukost", "Middag", ...]
}
```

#### get_recipe

```python
@mcp.tool()
def get_recipe(url: str) -> dict[str, Any]
```

**Parameters:**
- `url` (required): Valid Coop recipe URL

**Returns:** Full recipe data as specified in 3.2

#### get_recipe_categories

```python
@mcp.tool()
def get_recipe_categories() -> dict[str, Any]
```

**Returns:**
```json
{
  "categories": ["Frukost", "Middag", "Fruktastyr", ...]
}
```

#### scale_recipe

```python
@mcp.tool()
def scale_recipe(
    url: str,
    target_servings: int
) -> dict[str, Any]
```

**Parameters:**
- `url` (required): Valid Coop recipe URL
- `target_servings` (required): Target number of portions

**Returns:**
```json
{
  "original_servings": 4,
  "target_servings": 6,
  "ingredients": [
    {
      "original": "4 ägg",
      "scaled": "6 ägg",
      "scalable": true
    },
    {
      "original": "smör eller olja till stekning",
      "scaled": "smör eller olja till stekning",
      "scalable": false
    }
  ]
}
```

#### compare_recipes (NEW)

```python
@mcp.tool()
def compare_recipes(recipe_ids: list[str]) -> dict[str, Any]
```

**Parameters:**
- `recipe_ids` (required): List of recipe IDs to compare

**Returns:**
```json
{
  "recipes": [
    {
      "id": "abc123",
      "name": "Pannkakor",
      "description": "...",
      "image": "...",
      "cooking_time": 15,
      "preparation_time": 10,
      "total_time": 25,
      "servings": 4,
      "difficulty": "Easy",
      "rating": 4.7,
      "review_count": 120,
      "ingredients": [
        {"name": "mjöl", "quantity": "2 dl", "unit": "dl", "scalable": true},
        {"name": "ägg", "quantity": "4", "unit": "st", "scalable": false}
      ],
      "categories": ["Frukost", "Pannkakor"]
    }
  ]
}
```

## 4. Security Requirements

### 4.1 URL Allowlist
Only `coop.se` and `coopen.se` domains are allowed for recipe fetching.

### 4.2 Rate Limiting
- HTTP timeout: 15 seconds
- Max retries: 2
- Retry backoff: 1 second base

### 4.3 Input Validation
- Query length: max 200 characters
- Limit: max 50 results
- Categories: max 10

## 5. Docker Configuration

### 5.1 Dockerfile
```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir -e ".[dev]"
RUN useradd -m -u 1000 appuser
USER appuser
EXPOSE 8000
CMD ["uvicorn", "coop_mcp.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### 5.2 Environment Variables
| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| COOP_SUBSCRIPTION_KEY | Yes | - | Coop API subscription key |
| MCP_API_KEY | No | - | Optional API key for MCP endpoint |
| MCP_HOST | No | 0.0.0.0 | Server bind address |
| MCP_PORT | No | 8000 | Server port |

## 6. Testing Strategy

### 6.1 Unit Tests
- `test_coop_api.py` - Client with mocked HTTP responses
- `test_jsonld.py` - Parser with HTML fixtures
- `test_scaling.py` - Quantities and scaling calculations
- `test_service.py` - Service layer with mocked client
- `test_mcp_server.py` - Tool registration verification

### 6.2 Integration Tests (via API key)
- Real Coop API calls for search and retrieval
- Recipe page fetching and JSON-LD extraction

## 7. ChatGPT Plugin Configuration

### 7.1 manifest.json
```json
{
  "name": "Coop Recept",
  "description": "Sök och hämta recept från Coop Sverige genom MCP-verktyg.",
  "version": "1.0.0",
  "mcp": {
    "type": "http",
    "baseUrl": "http://localhost:8000/mcp",
    "transport": "streamable-http"
  }
}
```

### 7.2 Installation
1. Start MCP-server: `docker-compose up -d` eller `uv run python -m coop_mcp.main`
2. Install plugin i ChatGPT via "Custom GPTs" → "Create a GPT"
3. Lägg till MCP-konnektering i GPT:n
4. Ange server-URL: `http://localhost:8000/mcp`

## 8. Success Criteria

- [ ] All 5 MCP-verktyg är registrerade med tydliga scheman
- [ ] Sökning fungerar med query, ingredients, category
- [ ] Fullständiga recept hämtas med strukturerad JSON-LD-data
- [ ] Portionsanpassning korrekt beräknar nya mängder
- [ ] Jämförelse returnerar jämförbara receptdata
- [ ] Docker-containern startar med healthcheck
- [ ] Plugin manifest är korrekt formaterad
- [ ] Alla tester går igenom

## 9. Implementation Tasks

### Phase 1: API-klient och parser
1. Uppdatera `coop_api.py` med ingredients/filter-parameter
2. Komplettera `jsonld_parser.py` med tid, svårighet, näring

### Phase 2: Verktyg
3. Skapa `compare_recipes` i service-lagret
4. Registrera alla verktyg i `mcp_server.py` med schema

### Phase 3: Dokumentation
5. Skriv README.md
6. Skapa plugin/manifest.json

### Phase 4: Testning
7. Lägg till tester för nya funktioner
8. Kör och verifiera

## 10. File Changes

| File | Action | Description |
|------|--------|-------------|
| `src/coop_mcp/coop_api.py` | Modify | Add ingredients/category/sort_by |
| `src/coop_mcp/jsonld_parser.py` | Modify | Add time/difficulty/nutrition parsing |
| `src/coop_mcp/mcp_server.py` | Modify | Add schema definitions for tools |
| `src/coop_mcp/service.py` | Modify | Add compare_recipes function |
| `service.py` | Modify | Add parameter validation |
| `README.md` | Create | Dokumentation |
| `plugin/manifest.json` | Create | ChatGPT plugin manifest |
| `tests/test_service.py` | Modify | Add tests for compare_recipes |