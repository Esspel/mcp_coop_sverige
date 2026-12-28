# Patterns Error Handling

**Category**: Patterns
**Constraint ID**: ERR-001
**Title**: Client-safe error messages; log the full exception server-side
**Description**: MCP tool errors go through `_safe_error`: the full exception is logged server-side (via `_log_safe` for safe rendering), and the MCP client receives only a generic message ("An internal error occurred while processing your request"). HTTP auth failures return generic JSON errors (401/429) with no internals.
**Rationale**: Raw exception strings can contain stack traces, file paths, SQL details, or upstream response bodies that include cookies/tokens; leaking them to MCP clients breaks the security checklist.
**Severity**: High
**Layer**: Code
**References**: mm-anti-pattern-detector output ("No stack traces/paths/cookies leaked to clients"); src/coop_mcp/service.py `_safe_error`; src/coop_mcp/security.py `_unauthorized` / `_rate_limited`

## Rules
- Never return raw exception text to MCP clients; log it server-side and return a generic message.
- HTTP 401/429 responses use generic JSON `{"error": ...}` with no internals.
- All logged exception content passes through `_log_safe` first.

## Examples

### _safe_error
```python
def _safe_error(exc: Exception) -> str:
    logger.exception("MCP tool error: %s", _log_safe(exc))
    return "An internal error occurred while processing your request"
```

### Generic HTTP errors
```python
def _unauthorized(detail: str = "Invalid or missing MCP-API-Key") -> JSONResponse:
    return JSONResponse(status_code=401, content={"error": detail})

def _rate_limited() -> JSONResponse:
    return JSONResponse(status_code=429, content={"error": "Too many requests — slow down and try again later"})
```

## Anti-patterns

### Leaking exception details to the client
```python
# BAD: raw exception text can contain paths, SQL, cookies
return f"Error: {exc}"
```
