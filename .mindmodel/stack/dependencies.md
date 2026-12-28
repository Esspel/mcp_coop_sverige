# Stack Dependencies

**Category**: Stack
**Constraint ID**: DEP-001
**Title**: Dependency policy — pin the git dep exactly, use lower-bound ranges for libraries
**Description**: Runtime libraries use lower-bound ranges (`fastmcp>=4.0.0,<5`, `beautifulsoup4>=4.12`, `httpx>=0.27`, `cryptography>=42.0`); the `coop-api` dependency is pinned to an exact git commit (`git+https://github.com/Esspel/coop-api@29d4a2253a895ab55d04f25e9a1e16a616c32a4c`). Dev tooling: pytest>=8.0, pytest-asyncio>=0.23, pytest-mock>=3.14, ruff>=0.4, mypy>=1.8.
**Rationale**: An unpinned git requirement plus a stale uv.lock installed an older coop-api whose `CoopAsyncClient` lacked required endpoints, causing `AttributeError` at runtime. Exact pins make the lock reproducible; lower-bound ranges allow compatible updates without breaking API.
**Severity**: High
**Layer**: Architecture
**References**: mm-dependency-mapper output; pyproject.toml dependencies; pyproject.toml comment "An unpinned git req + stale uv.lock installed an older coop-api whose CoopAsyncClient lacked them (AttributeError at runtime). Bump together."

## Rules
- Pin `coop-api` to an exact commit hash in pyproject.toml; never use an unpinned git URL.
- Keep uv.lock in sync with pyproject.toml (run `uv lock` / `uv sync`).
- Use lower-bound ranges for third-party libraries; add an upper bound only where the API is not stable.

## Examples

### Exact git pin
```toml
# pyproject.toml
"coop-api @ git+https://github.com/Esspel/coop-api@29d4a2253a895ab55d04f25e9a1e16a616c32a4c",
```

### Library ranges
```toml
# pyproject.toml
dependencies = [
    "fastmcp>=4.0.0,<5",
    "beautifulsoup4>=4.12",
    "httpx>=0.27",
    "cryptography>=42.0",
]
```

## Anti-patterns

### Unpinned git dependency
```toml
# BAD: unpinned git req + stale uv.lock installs an older coop-api
"coop-api @ git+https://github.com/Esspel/coop-api",
```
