# Style Naming

**Category**: Style
**Constraint ID**: NAM-001
**Title**: Naming conventions — snake_case, UPPER_CASE constants, dataclasses for models
**Description**: Code follows PEP 8 with project-specific choices observed in the codebase: functions/variables/methods are snake_case; module-level constants are UPPER_CASE (e.g. `HTTP_TIMEOUT`, `MAX_QUERY_LENGTH`, `MCP_API_KEY_HEADER`, `ALLOWED_COOP_DOMAINS`); data models are frozen dataclasses (`Config`, `User`); modules have docstrings; MCP tool functions are snake_case with tool `name=` in mcp_server.py.
**Rationale**: Consistent naming keeps the codebase greppable and matches ruff rules (E, F, I, W) and mypy strict.
**Severity**: Low
**Layer**: Code
**References**: mm-convention-extractor output; src/coop_mcp/config.py, src/coop_mcp/auth.py

## Rules
- Use snake_case for functions, methods, variables, and parameters.
- Use UPPER_CASE for module-level constants.
- Model classes use `@dataclass(frozen=True)`.

## Examples

### Constants
```python
HTTP_TIMEOUT: float = 15.0
MAX_QUERY_LENGTH = 200
MCP_API_KEY_HEADER = "MCP-API-Key"
```

### Dataclass model
```python
@dataclass(frozen=True)
class Config:
    http_host: str
    http_port: int
    api_path: str
```

## Anti-patterns

### CamelCase locals
```python
# BAD: violates PEP 8 / ruff naming
def get_user_by_api_key(apiKey):
    ...
```
