# Components UI

**Category**: Components
**Constraint ID**: UI-001
**Title**: /ui static mount from src/coop_mcp/ui/dist; warn when the dist is missing
**Description**: `main.py` mounts the built UI assets at `/ui` via Starlette StaticFiles from `src/coop_mcp/ui/dist` (relative to the package). If the dist directory does not exist, the app logs a warning telling to run `npm run build` in `src/coop_mcp/ui`. `/ui` assets are exempt from the per-user auth middleware (availability).
**Rationale**: The UI is a static widget; without the dist mount the /ui routes 404. The warning surfaces build drift instead of failing silently.
**Severity**: Medium
**Layer**: Architecture
**References**: main.py build_app; .github/workflows/ci.yml (npm run build step)

## Rules
- Mount `/ui` StaticFiles from `Path(__file__).parent / "ui" / "dist"`.
- Log a warning (not an error) when the dist is missing; instruct to run `npm run build` in `src/coop_mcp/ui`.
- Keep `/ui` paths exempt from the auth middleware.

## Examples

### UI mount (main.py)
```python
ui_dist_dir = Path(__file__).parent / "ui" / "dist"
if ui_dist_dir.exists():
    app.mount("/ui", StaticFiles(directory=ui_dist_dir), name="ui")
else:
    logger.warning(f"UI dist directory not found at {ui_dist_dir}. Run 'npm run build' in src/coop_mcp/ui")
```

## Anti-patterns

### Failing when dist is missing
```python
# BAD: hard failure at import time when the UI has not been built
app.mount("/ui", StaticFiles(directory=ui_dist_dir), name="ui")
```
