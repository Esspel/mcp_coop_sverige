# Patterns Testing

**Category**: Patterns
**Constraint ID**: TEST-001
**Title**: pytest configuration — testpaths=["tests"], asyncio_mode="auto"
**Description**: pytest is configured in pyproject.toml: `testpaths = ["tests"]` and `asyncio_mode = "auto"` (async test functions run without `@pytest.mark.asyncio`). Dev dependencies: pytest>=8.0, pytest-asyncio>=0.23, pytest-mock>=3.14.
**Rationale**: `asyncio_mode = "auto"` removes boilerplate for async tests; `testpaths` makes bare `pytest` run the suite.
**Severity**: Medium
**Layer**: Code
**References**: mm-convention-extractor output; pyproject.toml `[tool.pytest.ini_options]`

## Rules
- Keep `testpaths = ["tests"]` and `asyncio_mode = "auto"` in pyproject.toml.
- Write async tests as plain `async def test_...` functions; no asyncio markers needed.

## Examples

### pytest config
```toml
# pyproject.toml
[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
```

### Async test without markers
```python
async def test_search_filters():
    result = await search_recipes(query="kyckling")
    assert result["returned_count"] > 0
```

## Anti-patterns

### Marking every async test
```python
# BAD: redundant with asyncio_mode = "auto"
import pytest

@pytest.mark.asyncio
async def test_x():
    pass
```
