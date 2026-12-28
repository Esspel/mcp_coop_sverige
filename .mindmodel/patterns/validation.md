# Patterns Validation

**Category**: Patterns
**Constraint ID**: VAL-001
**Title**: Input validation at trust boundaries — recipe ids, servings, upstream URLs
**Description**: Untrusted inputs are validated before use: recipe ids must be digit-only (`_validated_recipe_id` rejects non-digits, path traversal, CRLF, commas); servings are parsed via `parse_servings` (int/float used directly, strings extract the first number, must be positive); upstream URLs are validated by `is_allowed_coop_url` (exact allow-listed Coop host, http(s), no credentials/port/backslash/control/space) and `safe_coop_url` (relative paths joined to the Coop website base, absolute URLs kept only if allowed, anything else replaced by a synthesized safe URL).
**Rationale**: These are trust boundaries (MCP tool args, upstream API responses); without validation, ids can break upstream URLs, servings can crash scaling, and unvalidated URLs enable SSRF/phishing/javascript: URLs.
**Severity**: High
**Layer**: Code
**References**: mm-anti-pattern-detector output (parser-differential SSRF/phishing); src/coop_mcp/service.py `_validated_recipe_id`, `parse_servings`; src/coop_mcp/security.py `is_allowed_coop_url`, `safe_coop_url`

## Rules
- Recipe ids: `str(recipe_id).strip()` must be all digits; otherwise raise ValueError.
- Servings: accept int/float directly (must be positive), or strings containing a number (first number wins); None/empty/unparseable raise ValueError.
- URLs: reject anything that is not a string, contains forbidden chars, or whose parsed host is not in `ALLOWED_COOP_DOMAINS`; never pass upstream URLs through unchecked.

## Examples

### Recipe id validation
```python
def _validated_recipe_id(recipe_id: Any) -> int | str:
    text = str(recipe_id).strip()
    if not text or not text.isdigit():
        raise ValueError(f"Invalid recipe id: {_log_safe(recipe_id)!r}")
    return int(text)
```

### Servings parsing
```python
def parse_servings(value: int | float | str | None) -> int:
    if value is None:
        raise ValueError("Servings value is missing")
    if isinstance(value, (int, float)):
        if value <= 0:
            raise ValueError(f"Servings must be positive, got {value}")
        return int(value)
    if isinstance(value, str):
        match = re.search(r"(\d+(?:[.,]\d+)?)", value.replace(",", "."))
        if match:
            parsed = float(match.group(1))
            if parsed <= 0:
                raise ValueError(f"Servings must be positive, got {parsed}")
            return int(parsed)
    raise ValueError(f"Could not parse servings from: {value!r}")
```

### URL validation
```python
def is_allowed_coop_url(url: str) -> bool:
    if not isinstance(url, str) or not url:
        return False
    if _has_forbidden_chars(url):
        return False
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    return host in ALLOWED_COOP_DOMAINS
```

## Anti-patterns

### Trusting upstream ids/URLs
```python
# BAD: id used directly in a URL; "../" can rewrite the path
url = f"https://external.api.coop.se/x/{recipe_id}"
```
