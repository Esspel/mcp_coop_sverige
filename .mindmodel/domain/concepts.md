# Domain Concepts

**Category**: Domain
**Constraint ID**: DOM-001
**Title**: Coop Recept domain vocabulary
**Description**: The service is a Coop Recept MCP server. Core concepts: recipes (recept) with servings (portioner), ingredients, categories/meal types/difficulty/special diet; shopping lists (inköpslistor); stores (butiker) with coordinates and offers; personal offers (personliga erbjudanden); user accounts with per-user API keys and an encrypted Coop session cookie (`.AspNetCore.Cookies`). Tools: `search_recipes`, `get_recipe`, `scale_recipe`, `get_shopping_lists`, `get_personal_offers`, `get_stores_by_coordinates`, `get_store_info`, `get_store_offers`.
**Rationale**: Shared vocabulary keeps tool descriptions, parsing, and tests aligned with the Swedish Coop domain and the upstream API shapes.
**Severity**: Medium
**Layer**: Documentation
**References**: mm-domain-extractor output; src/coop_mcp/config.py constants; mcp_server.py tool names

## Rules
- Use the domain terms consistently: recipe, servings, ingredients, shopping list, store, personal offer, user account, Coop cookie.
- Tool names are snake_case and match the domain (e.g. `search_recipes`, `scale_recipe`).
- Swedish user-facing copy is allowed; code identifiers stay English.

## Examples

### Domain constants
```python
COOKIE_NAME = ".AspNetCore.Cookies"
SHOPPING_LIST_BASE = "https://proxy.api.coop.se/digital/shoppinglist"
PERSONAL_OFFERS_BASE = "https://external.api.coop.se/dke/offers"
STORE_BASE = "https://proxy.api.coop.se/external/store"
```

### Tool names
```python
@mcp.tool(name="search_recipes", description="Search Coop recipes. ...")
async def search_recipes(...): ...
```

## Anti-patterns

### Inventing synonyms
```python
# BAD: "dish"/"meal" instead of the domain term "recipe"
async def search_dishes(...): ...
```
