# Architecture Organization

**Category**: Architecture
**Constraint ID**: ORG-001
**Title**: Module layout — src/coop_mcp, ui, tests, plugin, docs
**Description**: The repo root holds pyproject.toml/uv.lock (Python package `coop-mcp`), `src/coop_mcp/` (package modules: __init__, __main__, auth, config, coop_api, ingredient_parser, jsonld_parser, main, mcp_server, security, service, web, SKILL.md), `src/coop_mcp/ui/` (UI sources, built to `src/coop_mcp/ui/dist`), `tests/` (pytest suite), `plugin/manifest.json`, `docs/`, plus root config (Dockerfile, compose.yaml, .github/workflows/ci.yml).
**Rationale**: A stable, conventional layout keeps discovery cheap and matches the CI commands (`ruff check src/coop_mcp`, `mypy src/coop_mcp --strict`, pytest with testpaths=["tests"]).
**Severity**: Medium
**Layer**: Architecture
**References**: mm-code-clusterer output; repo root listing; pyproject.toml [tool.pytest.ini_options]

## Rules
- Python package lives in `src/coop_mcp/`; tests live in `tests/` (pytest `testpaths = ["tests"]`).
- UI sources live in `src/coop_mcp/ui/`; built assets go to `src/coop_mcp/ui/dist` and are mounted at `/ui`.
- CI runs ruff, mypy --strict, and pytest; keep those green.

## Examples

### Package layout
```text
src/coop_mcp/
  __init__.py  __main__.py  auth.py  config.py  coop_api.py
  ingredient_parser.py  jsonld_parser.py  main.py  mcp_server.py
  security.py  service.py  web.py  SKILL.md
  ui/ (sources) -> ui/dist (built)
tests/
plugin/manifest.json
```

### CI checks (from .github/workflows/ci.yml)
```bash
ruff check src/coop_mcp
mypy src/coop_mcp --strict
pytest
```

## Anti-patterns

### Scattering modules across the repo root
```text
# BAD: logic files at repo root instead of src/coop_mcp/
utils.py  service.py  parsers.py
```
