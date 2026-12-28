# Ops Deployment

**Category**: Ops
**Constraint ID**: OPS-001
**Title**: Deployment — required env (COOP_ENCRYPTION_KEY), optional COOP_USERS_DB, MCP_HOST/PORT/API_PATH, /healthz healthcheck, TLS termination note
**Description**: `COOP_ENCRYPTION_KEY` is required (Fernet key for encrypting user Coop cookies at rest; generate via `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`). `COOP_USERS_DB` overrides the SQLite user DB path (default `~/.coop_mcp/users.db`). Server config comes from env: `MCP_HOST` (default 0.0.0.0), `MCP_PORT` (default 8000), `MCP_API_PATH` (default /mcp). The container healthcheck hits `/healthz`. compose.yaml requires COOP_ENCRYPTION_KEY in .env and persists the user DB in a volume; the 8001:8000 port mapping is for local/LAN testing only — do not publish 8001 to the internet in production (nginx/Cloudflare TLS terminates in front; proxy to the container over the docker network).
**Rationale**: Missing the Fernet key means cookies cannot be stored safely; wrong host/port breaks the service; healthcheck verifies availability; exposing the MCP endpoint in cleartext is a security issue.
**Severity**: High
**Layer**: Architecture
**References**: mm-stack-detector output; compose.yaml; src/coop_mcp/config.py; src/coop_mcp/main.py (DNS rebinding protection disabled note)

## Rules
- Require `COOP_ENCRYPTION_KEY` (Fernet key) in every deployment environment.
- Configure `MCP_HOST`, `MCP_PORT`, `MCP_API_PATH` via env (defaults 0.0.0.0 / 8000 / /mcp).
- Keep the `/healthz` endpoint available for the container healthcheck.
- Do not publish the MCP port to the internet in production; let TLS terminate in front.

## Examples

### Required env (compose.yaml)
```yaml
environment:
  - COOP_ENCRYPTION_KEY=${COOP_ENCRYPTION_KEY:?set COOP_ENCRYPTION_KEY in .env}
  - COOP_USERS_DB=${COOP_USERS_DB:-/data/users.db}
  - MCP_HOST=0.0.0.0
  - MCP_PORT=8000
```

### Healthcheck (compose.yaml)
```yaml
healthcheck:
  test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz')"]
```

## Anti-patterns

### Missing Fernet key
```yaml
# BAD: cookies cannot be encrypted at rest
environment:
  - COOP_USERS_DB=/data/users.db
```
