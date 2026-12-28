# Ops Database

**Category**: Ops
**Constraint ID**: DB-001
**Title**: SQLite (stdlib) for user accounts and audit log; cookies encrypted at rest
**Description**: User accounts and the audit log are stored in SQLite (stdlib `sqlite3`). The DB path comes from `COOP_USERS_DB` (default `~/.coop_mcp/users.db`). Tables: `users` (id, username UNIQUE, api_key_hash, coop_cookie_encrypted, created_at) and `audit_log`. `init_db()` is idempotent (`CREATE TABLE IF NOT EXISTS`). Coop cookies are Fernet-encrypted at rest via `COOP_ENCRYPTION_KEY`; plaintext cookie exists only in memory during a single request.
**Rationale**: SQLite keeps the deployment dependency-free; encrypting cookies at rest is required (Confidentiality); the audit log records register/login actions per user.
**Severity**: High
**Layer**: Code
**References**: mm-stack-detector output; src/coop_mcp/auth.py (User model, init_db, Fernet usage); compose.yaml volume for /data

## Rules
- Use stdlib `sqlite3`; no extra DB dependency.
- Store `coop_cookie_encrypted` (Fernet ciphertext); never store the plaintext cookie.
- `init_db()` must use `CREATE TABLE IF NOT EXISTS` (idempotent).

## Examples

### User model (auth.py)
```python
@dataclass(frozen=True)
class User:
    id: str
    username: str
    api_key_hash: str
    coop_cookie_encrypted: str | None
    created_at: str
```

### DB path resolution
```python
def _db_path() -> Path:
    return Path(os.environ.get("COOP_USERS_DB", USERS_DB_PATH))
```

## Anti-patterns

### Storing plaintext cookies
```python
# BAD: cookie plaintext in the DB
conn.execute("INSERT INTO users (id, username, api_key_hash, coop_cookie) VALUES (?,?,?,?)", (uid, name, key_hash, cookie))
```
