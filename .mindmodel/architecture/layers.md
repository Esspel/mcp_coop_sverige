# Architecture Layers

**Category**: Architecture
**Constraint ID**: ARCH-001
**Title**: Layering — config, security/auth, service, parsers, web, MCP server
**Description**: The package is layered: `config.py` (constants + env config), `security.py` (URL allow-list, per-user auth middleware, rate limiting, generic errors), `auth.py` (user accounts, encrypted cookies, contextvar isolation), `service.py` (business logic, parsing helpers, safe logging/error helpers), `ingredient_parser.py` / `jsonld_parser.py` (upstream payload parsing), `web.py` (onboarding web routes), `mcp_server.py` (FastMCP tool registration), `main.py` (Starlette app assembly).
**Rationale**: Clear layers keep security/auth concerns out of service logic and parsing out of the web layer; each layer has a single responsibility and is independently testable.
**Severity**: High
**Layer**: Architecture
**References**: mm-code-clusterer output; src/coop_mcp/*.py structure; main.py build_app docstring

## Rules
- `config.py` holds constants and env loading; no business logic.
- `security.py` + `auth.py` own authentication, per-user client binding, URL validation, and generic error responses.
- `service.py` owns business logic and the safe logging/error helpers (`_log_safe`, `_safe_error`).
- Parsers (`ingredient_parser.py`, `jsonld_parser.py`) translate upstream payloads; they never call the network.
- `mcp_server.py` registers tools; `main.py` assembles the Starlette app with web routes and static mounts.

## Examples

### Layer imports (service.py)
```python
from .coop_api import CoopAsyncClient
from .ingredient_parser import parse_ingredients
from .security import is_allowed_coop_url, safe_coop_url
```

### App assembly (main.py)
```python
app = mcp.http_app(transport="streamable-http", path=cfg.api_path, middleware=middleware)
app.routes.append(Route("/", landing_page, methods=["GET"]))
```

## Anti-patterns

### Business logic in the web layer
```python
# BAD: web.py imports service internals and builds responses inline
from .service import _safe_error
```
