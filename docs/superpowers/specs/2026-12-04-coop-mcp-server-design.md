# Design: Coop MCP Server och ChatGPT Plugin

**Date:** 2026-12-04  
**Status:** Draft  
**Author:** Claude Code

## 1. Problem Statement

Bygg en komplett MCP-server som exponerar Coop Sveriges recept genom MCP-verktyg och skapa en privat ChatGPT-plugin som ansluter till servern.

### Goal: Coop Recipe MCP Server

Gör det möjligt för ChatGPT att:
- Söka efter recept hos Coop med fritext, ingredienser och kategorier
- Hämta fullständiga recept med strukturerad JSON-LD-data
- Anpassa portionsmängder
- Jämföra flera recept

### Goal: Privat ChatGPT-plugin

Skapa en privat plugin som ChatGPT kan ansluta till via MCP.

## 2. Current State Analysis

### Existing Codebase

Projektet har redan en grundstruktur med följande komponenter:

| Fil | Status | Beskrivning |
|-----|--------|-------------|
| `config.py` | ✅ Existerande | Konfiguration via env-variabler |
| `coop_api.py` | ✅ Existerande | Coop API-klient med sökning |
| `jsonld_parser.py` | ✅ Existerande | JSON-LD-parser för Schema.org Recipe |
| `scaling.py` | ✅ Existerande | Portionsanpassning |
| `service.py` | ✅ Existerande | Affärslogik |
| `mcp_server.py` | ⚠️ Grundläggande | Har grundläggande verktyg |
| `main.py` | ✅ Existerande | Starlette-app med health endpoint |
| `security.py` | ✅ Existerande | URL allowlist och API-key middleware |

### MCP-verktyg (sådana som finns idag)

```python
search_recipes(query, categories, limit)  # Returnerar lista av recept
get_recipe(recipe_id, url)  # Returnerar fullt recept
get_recipe_categories()  # Returnerar kategorier
scale_recipe(recipe_id, servings)  # Anpassar portioner
```

### Saknas och behöver implements

1. **`compare_recipes`** - Jämför flera recept
2. **`compare_recipes` i MCP-servern** - Inte registrerat än
3. **Parametrar och JSON-scheman** - Verktygen saknar tydliga scheman
4. **MCP-transport konfiguration** - Streamable HTTP
5. **README.md** - Dokumentation saknas
6. **Plugin-mappens struktur** - tom

## 3. Architectural Design

### 3.1 Komponentdiagram

```
┌─────────────────────────────────────────────────────────────────┐
│                        ChatGPT (Client)                         │
└────────────────────────┬────────────────────────────────────────┘
                         │ MCP over HTTP
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                    MCP-server (Starlette)                        │
│  ┌─────────────────┐  ┌──────────────────┐  ┌─────────────────┐│
│  │  HTTP Handler   │──│  MCP Router      │──│  Health Check   ││
│  └─────────────────┘  └──────────────────┘  └─────────────────┘│
│                                              │                  │
│  ┌───────────────────────────────────────────┼─────────────────┐│
│  │              MCP Tools Layer              │                 │
│  │  @tool() search_recipes                   │                 │
│  │  @tool() get_recipe                       │                 │
│  │  @tool() get_recipe_categories            │                 │
│  │  @tool() scale_recipe                     │                 │
│  │  @tool() compare_recipes                  │                 │
│  └───────────────────────────────────────────┼─────────────────┘
│                                               │
│  ┌─────────────────┐  ┌─────────────────┐    │
│  │  Service Layer  │  │  Config/Security│    │
│  │                 │  │                 │    │
│  └─────────────────┘  └─────────────────┘    │
└────────────────────────────────────────────────┘
                         │
         ┌───────────────┼───────────────┐
         ▼               ▼               ▼
┌─────────────────┐ ┌─────────────┐ ┌─────────────┐
│   Coop API      │ │   HTTP      │ │   Local     │
│   (REST)        │ │   Client    │ │   File      │
└─────────────────┘ └─────────────┘ └─────────────┘
```

### 3.2 Data Flow

```
search_recipes(query, ingredients, category, limit, sort_by):
    1. Validera parametrar
    2. Anropa CoopAPIClient.search()
    3. Normalisera resultat
    4. Returnera strukturerad response

get_recipe(url):
    1. Validera URL (allowlist)
    2. Hämta HTML-sida via HTTP
    3. Parsa JSON-LD från <script type="application/ld+json">
    4. Normalisera Recipe-data
    5. Returnera fullständigt recept

compare_recipes(recipe_ids):
    1. Hämta varje recept med get_recipe()
    2. Extrhera jämförbara fält:
       - namn, beskrivning, bild
       - tillagningstid, portions, svårighetsgrad
       - betyg, antal röster
       - ingredienser (namn + mängd)
    3. Returnera jämförelseobjekt
```

## 4. Implementation Details

### 4.1 Coop API-klienten (`coop_api.py`)

**Uppdateringar behövs:**
- Lägg till stöd för `ingredients` parameter i sökning
- Lägg till `sort_by` parameter
- Förbättra felhantering

**Ny funktion:**
```python
def search(
    query: str | None = None,
    ingredients: list[str] | None = None,
    category: str | None = None,
    limit: int | None = None,
    sort_by: str | None = None
) -> dict[str, Any]:
```

### 4.2 JSON-LD-parsern (`jsonld_parser.py`)

**Existerande funktioner:**
- `_extract_json_ld_nodes()` - Extrherar JSON-LD från HTML
- `_flatten_json_ld()` - Flattenar @graph och listor
- `_is_recipe()` - Identifierar Recipe-objekt
- `normalize_recipe()` - Normaliserar till strukturerad data

**Mangos information som behöver läggas till:**
- `nutrition` (nutritionInformation)
- `cookTime`, `prepTime`, `totalTime` som ISO 8601 eller minuter
- `difficulty` (cookDifficulty)
- `datePublished`
- `author` som objekt
- `image` som lista av URL:er

### 4.3 Portionsanpassning (`scaling.py`)

**Existerande:**
- `parse_quantity()` - Parser mängder (heltal, bråktal, decimaler)
- `scale_ingredients()` - Skalning med faktor
- `format_quantity()` - Formaterar resultat

**Mangos förbättringar:**
- Bättre hantering av "smör eller olja till stekning" typ ingredienser
- Användning i `scale_recipe` verktyget

### 4.4 Nytt verktyg: `compare_recipes`

**Parameter:**
- `recipe_ids: list[str]` - Lista med recept-ID:n

**Return:**
```json
{
  "recipes": [
    {
      "id": "123",
      "name": "Pannkakor",
      "description": "...",
      "image": "url",
      "cooking_time": "PT15M",
      "preparation_time": "PT10M",
      "total_time": "PT25M",
      "servings": 4,
      "difficulty": "Easy",
      "rating": 4.5,
      "review_count": 120,
      "ingredients": [
        {"name": "mjöl", "quantity": "2 dl", "scalable": true},
        {"name": "ägg", "quantity": "2 st", "scalable": false}
      ],
      "categories": ["Frukost", "Pannkakor"]
    }
  ]
}
```

### 4.5 MCP-server (`mcp_server.py`)

**Krav enligt uppgift:**
- Alla verktyg ska ha tydliga beskrivningar
- JSON-schemamar definierade
- Returnera strukturerad JSON

**Verktygsdefinitioner:**

#### `search_recipes`
```python
@mcp.tool()
def search_recipes(
    query: str | None = None,
    ingredients: list[str] | None = None,
    category: str | None = None,
    limit: int = 10,
    sort_by: str | None = None
) -> dict[str, Any]:
    """Search Coop recipes by query, ingredients, and/or category.
    
    Returns structured search results with recipe IDs, names, descriptions,
    images, ratings, cooking times, servings, and URLs.
    """
```

#### `get_recipe`
```python
@mcp.tool()
def get_recipe(
    url: str
) -> dict[str, Any]:
    """Get a complete recipe from a Coop recipe URL.
    
    Returns full recipe details including ingredients with quantities,
    cooking instructions, preparation times, difficulty, ratings, and images.
    """
```

#### `get_recipe_categories`
```python
@mcp.tool()
def get_recipe_categories() -> dict[str, Any]:
    """List all available recipe categories from Coop."""
```

#### `scale_recipe`
```python
@mcp.tool()
def scale_recipe(
    url: str,
    target_servings: int
) -> dict[str, Any]:
    """Scale a recipe's ingredients to a target number of servings.
    
    Returns original and scaled ingredient quantities.
    """
```

#### `compare_recipes` (NYT)
```python
@mcp.tool()
def compare_recipes(
    recipe_ids: list[str]
) -> dict[str, Any]:
    """Compare multiple recipes side by side.
    
    Returns comparable information like cooking time, servings,
    ingredients, ratings for each recipe.
    """
```

## 5. Docker och Deployment

### 5.1 Dockerfile (bestämd)

Existerande Dockerfile används som grund. Förbättringar:

1. Lägg till healthcheck i container
2. Använd non-root användare (redan implementerat)

### 5.2 compose.yaml (redan existerande)

Existerande konfiguration är bra. Kan förbättras med:

```yaml
healthcheck:
  test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz')"]
  interval: 30s
  timeout: 5s
  retries: 3
  start_period: 5s
```

### 5.3 Säkerhetsaspekter

- [x] API-nycklar via env-variabler
- [x] URL allowlist (bara coop.se domäner)
- [x] HTTP timeout (15s)
- [x] Retry-logik
- [x] Max query length/gränser

## 6. Testing

### Existerande tester

- `test_coop_api.py` - Coop API-klient
- `test_jsonld.py` - JSON-LD-parser
- `test_scaling.py` - Portionsanpassning
- `test_service.py` - Service-lager
- `test_mcp_server.py` - MCP-server (grundläggande)

### Nya tester att skapa

1. `test_service.py` - Lägg till test för `compare_recipes`
2. `test_mcp_server.py` - Lägg till test för verktygsregistrering
3. Mockade HTTP-svar för Coop API

## 7. ChatGPT Plugin

Enligt [MCP för ChatGPT](https://github.com/modelcontextprotocol/docs/blob/main/docs/building-mcp-clients/chatgpt.md):

### Plugin struktur

```
plugin/
├── manifest.json       # Plugin-definition
├── dist/               # Byggda filer (om nödvändigt)
└── README.md          # Plugin-dokumentation
```

### manifest.json

```json
{
  "name": "Coop Recept",
  "description": "Sök och hämta recept från Coop Sverige",
  "version": "1.0.0",
  "mcp": {
    "type": "http",
    "baseUrl": "http://localhost:8000/mcp",
    "transport": "streamable-http"
  }
}
```

## 8. Implementation Order

1. Förbättra Coop API-klienten med nya parametrar
2.uppdatera JSON-LD-parsern med tillagningstid, svårighetsgrad osv.
3. Implementera `compare_recipes` verktyget
4. Uppdatera MCP-serverns verktygsdefinitioner med tydliga scheman
5. Lägg till tester för nya funktioner
6. Skriv README.md
7. Skapa ChatGPT-plugin manifest

## 9. Miljövariabler

| Variabel | Beskrivning | Krav |
|----------|-------------|------|
| `COOP_SUBSCRIPTION_KEY` | Coop API nyckel | Ja |
| `MCP_API_KEY` | API nyckel för MCP | Nej |
| `MCP_HOST` | Server host | Nej (default: 0.0.0.0) |
| `MCP_PORT` | Server port | Nej (default: 8000) |

## 10. Success Criteria

- [ ] MCP-servern startar och kör korrekt
- [ ] Alla 5 verktyg är registrerade och fungerar
- [ ] Sökning fungerar med query, ingredients, category
- [ ] Fullständiga recept hämtas med strukturerad data
- [ ] Portionsanpassning fungerar korrekt
- [ ] Jämförelse fungerar mellan flera recept
- [ ] Docker-containern startar
- [ ] ChatGPT-plugin kan ansluta till servern
- [ ] Alla tester går igenom

## Appendices

### Appendix A: Coop API Response Exempel

```json
{
  "results": {
    "count": 100,
    "items": [
      {
        "id": "12345",
        "name": "Havrepannkakor",
        "description": "Lektorisk beskrivning",
        "url": "https://www.coop.se/recept/havrepannkakor",
        "image_url": "https://www.coop.se/images/havrepannkakor.jpg",
        "average_rating": 4.7,
        "cooking_time": "PT15M",
        "yield_value": 4,
        "categories": ["Frukost", "Pannkakor"]
      }
    ],
    "facets": [
      {"values": [{"name": "Frukost"}, {"name": "Middag"}, ...]}
    ]
  }
}
```

### Appendix B: JSON-LD Recipe Exempel

```json
{
  "@context": "https://schema.org",
  "@type": "Recipe",
  "name": "Havrepannkakor",
  "recipeIngredient": [
    "6 dl havredryck",
    "3 5/2 dl havregryn",
    "4 ägg",
    "1/2 tsk salt",
    "smör eller olja till stekning"
  ],
  "recipeInstructions": [
    {
      "@type": "HowToSection",
      "name": "Gör så här",
      "itemListElement": [
        {
          "@type": "HowToStep",
          "text": "Blanda ingredienserna."
        },
        {
          "@type": "HowToStep",
          "text": "Servera gärna."
        }
      ]
    }
  ],
  "recipeYield": "4",
  "cookTime": "PT15M",
  "prepTime": "PT10M",
  "totalTime": "PT25M",
  "cookDifficulty": "Easy",
  "nutritionInformation": {
    "calories": "250 kcal",
    "fatContent": "5 g"
  }
}
```