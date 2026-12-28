# Stack Backend

**Category**: Stack
**Constraint ID**: STACK-001
**Title**: Python >=3.10 baseline
**Description**: The package targets Python >=3.10: `requires-python = ">=3.10"` in pyproject.toml, mypy `python_version = "3.10"`, and ruff `target-version = "py310"`. Code must not rely on Python 3.11+ runtime features (e.g. `typing.Self`, `except*`).
**Rationale**: A single minimum version keeps the Docker image, CI, and local dev consistent; using the oldest supported version as the floor catches accidental reliance on newer stdlib/runtime features.
**Severity**: High
**Layer**: Code
**References**: mm-stack-detector output; pyproject.toml `[project] requires-python`, `[tool.ruff] target-version`, `[tool.mypy] python_version`

## Rules
- Keep `requires-python = ">=3.10"` in pyproject.toml.
- Keep mypy `python_version = "3.10"` and ruff `target-version = "py310"` in sync with `requires-python`.
- Use `from __future__ import annotations` in modules that need postponed annotation evaluation.

## Examples

### Python version floor
```toml
# pyproject.toml
[project]
requires-python = ">=3.10"
```

### Tool version pins
```toml
# pyproject.toml
[tool.ruff]
target-version = "py310"

[tool.mypy]
python_version = "3.10"
strict = true
```

## Anti-patterns

### Using Python 3.11+ syntax
```python
# BAD: typing.Self is 3.11+; breaks the 3.10 floor
from typing import Self

def f() -> Self: ...
```
