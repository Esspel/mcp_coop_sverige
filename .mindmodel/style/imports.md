# Style Imports

**Category**: Style
**Constraint ID**: IMP-001
**Title**: Import style — `from __future__ import annotations`, grouped imports, TYPE_CHECKING for circular deps
**Description**: Modules start with `from __future__ import annotations`. Imports are grouped stdlib → third-party → local (ruff `I` rule enforces isort order). Circular/type-only imports go under `if TYPE_CHECKING:` (e.g. `CoopAsyncClient` in auth.py/security.py). Local imports inside functions are used to break cycles (e.g. `from .auth import get_current_client` inside `get_client`).
**Rationale**: Postponed annotations keep runtime imports light; isort grouping keeps diffs clean; TYPE_CHECKING avoids circular imports between auth/security/service.
**Severity**: Low
**Layer**: Code
**References**: mm-convention-extractor output; src/coop_mcp/auth.py, src/coop_mcp/security.py, src/coop_mcp/service.py

## Rules
- Start modules with `from __future__ import annotations`.
- Group imports stdlib, third-party, local; ruff `I` enforces order.
- Use `if TYPE_CHECKING:` for type-only imports that would create cycles.

## Examples

### TYPE_CHECKING block
```python
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .coop_api import CoopAsyncClient
```

### Local import to break a cycle
```python
def get_client() -> "CoopAsyncClient":
    from .auth import get_current_client
    client = get_current_client()
    ...
```

## Anti-patterns

### Top-level circular import
```python
# BAD: auth imports security and security imports auth at module level
from .security import require_user_auth_for_path
```
