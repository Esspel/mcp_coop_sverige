# Patterns Logging

**Category**: Patterns
**Constraint ID**: LOG-001
**Title**: _log_safe — bounded, single-line log rendering (prevents log forging)
**Description**: All values that reach logs go through `_log_safe` (src/coop_mcp/service.py): NFKC-normalize, truncate to 200 chars, strip/replace C0/C1 control characters, DEL, tab, bidi and zero-width format characters, and encode remaining non-printables as `\xNN`/`\uNNNN` so a log line can never forge entries or smuggle terminal escapes.
**Rationale**: Upstream data (recipe names, user input) is untrusted; without sanitization a crafted value can forge log entries or inject terminal escape sequences.
**Severity**: Medium
**Layer**: Code
**References**: mm-anti-pattern-detector output; src/coop_mcp/service.py `_log_safe`

## Rules
- Pass every log-bound value through `_log_safe` before logging.
- Logs are single-line and bounded (max 200 chars).

## Examples

### _log_safe
```python
def _log_safe(value: Any) -> str:
    import unicodedata
    text = unicodedata.normalize("NFKC", str(value))[:200]
    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        cat = unicodedata.category(ch)
        if cp < 0x20 or cp == 0x7F or 0x80 <= cp <= 0x9F or cat.startswith("C") or cat == "Cf":
            if ch in "\r\n\t":
                out.append(" ")
            elif ch.isprintable():
                out.append(ch)
            else:
                out.append(f"\\x{cp:02x}" if cp <= 0xFF else f"\\u{cp:04x}")
        elif not ch.isprintable():
            out.append(f"\\x{cp:02x}" if cp <= 0xFF else f"\\u{cp:04x}")
        else:
            out.append(ch)
    return "".join(out)[:200]
```

## Anti-patterns

### Logging raw upstream values
```python
# BAD: recipe names/ids are untrusted; can forge log lines
logger.info("recipe %s", recipe.name)
```
