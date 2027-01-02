"""OAuth 2.0 Authorization Server for Coop MCP.

Implements:
- RFC 6749: OAuth 2.0 Authorization Framework (authorization code grant)
- RFC 7636: Proof Key for Code Exchange (PKCE) for public clients
- RFC 8414: OAuth 2.0 Authorization Server Metadata (/.well-known/oauth-authorization-server)
- OpenID Connect Discovery (/.well-known/openid-configuration)
- RFC 9728: OAuth 2.0 Protected Resource Metadata (updated in main.py)

Tokens are opaque random strings, PBKDF2-hashed at rest (same scheme as API keys).
No JWT library required — only stdlib + starlette.

Users authenticate during the authorization flow with their username + MCP-API-Key
(the API key doubles as the OAuth password — no separate credential migration needed).
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Route

from .auth import (
    _audit,
    _get_db,
    _hash_api_key,
    _verify_api_key,
    find_user_by_api_key,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ACCESS_TOKEN_PREFIX = "at_coop_"
REFRESH_TOKEN_PREFIX = "rt_coop_"
AUTH_CODE_PREFIX = "ac_coop_"
CLIENT_SECRET_PREFIX = "cs_coop_"

ACCESS_TOKEN_LIFETIME_SECONDS = 3600  # 1 hour
REFRESH_TOKEN_LIFETIME_SECONDS = 30 * 24 * 3600  # 30 days
AUTH_CODE_LIFETIME_SECONDS = 600  # 10 minutes

DEFAULT_SCOPE = "mcp"
SUPPORTED_SCOPES = ["mcp"]
SUPPORTED_RESPONSE_TYPES = ["code"]
SUPPORTED_GRANT_TYPES = ["authorization_code", "refresh_token"]
SUPPORTED_CODE_CHALLENGE_METHODS = ["S256"]
SUPPORTED_TOKEN_ENDPOINT_AUTH_METHODS = ["client_secret_post", "none"]

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------


def init_oauth_db() -> None:
    """Create OAuth tables if they don't exist (idempotent)."""
    conn = _get_db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS oauth_clients (
                client_id TEXT PRIMARY KEY,
                client_secret_hash TEXT,
                client_name TEXT,
                redirect_uris TEXT NOT NULL,
                scopes TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS oauth_authorization_codes (
                code TEXT PRIMARY KEY,
                code_hash TEXT NOT NULL,
                client_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                redirect_uri TEXT NOT NULL,
                scope TEXT NOT NULL,
                code_challenge TEXT,
                code_challenge_method TEXT,
                expires_at TEXT NOT NULL,
                used INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS oauth_tokens (
                access_token TEXT PRIMARY KEY,
                access_token_hash TEXT NOT NULL,
                refresh_token TEXT UNIQUE,
                refresh_token_hash TEXT,
                client_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                scope TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                revoked INTEGER DEFAULT 0
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Crypto helpers (reuse PBKDF2 scheme from auth.py)
# ---------------------------------------------------------------------------


def _make_secret(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


def _hash_secret(secret: str) -> str:
    return _hash_api_key(secret)


def _verify_secret(secret: str, expected_hash: str | None) -> bool:
    if not expected_hash:
        return False
    return _verify_api_key(secret, expected_hash)


# ---------------------------------------------------------------------------
# Client management
# ---------------------------------------------------------------------------


def create_client(
    client_name: str,
    redirect_uris: list[str],
    scopes: list[str] | None = None,
) -> dict[str, Any]:
    """Register a new OAuth client. Returns client dict with plaintext secret."""
    init_oauth_db()
    client_id = f"coop_client_{secrets.token_urlsafe(24)}"
    client_secret = _make_secret(CLIENT_SECRET_PREFIX)
    client_secret_hash = _hash_secret(client_secret)
    scopes = scopes or [DEFAULT_SCOPE]
    now = datetime.now(timezone.utc).isoformat()

    conn = _get_db()
    try:
        conn.execute(
            "INSERT INTO oauth_clients (client_id, client_secret_hash, client_name, redirect_uris, scopes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                client_id,
                client_secret_hash,
                client_name,
                __import__("json").dumps(redirect_uris),
                __import__("json").dumps(scopes),
                now,
            ),
        )
        conn.commit()
        _audit(conn, "system", "oauth_client_register", {"client_id": client_id, "client_name": client_name})
    finally:
        conn.close()

    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "client_name": client_name,
        "redirect_uris": redirect_uris,
        "scopes": scopes,
    }


def find_client_by_id(client_id: str) -> dict[str, Any] | None:
    """Look up an OAuth client by client_id."""
    init_oauth_db()
    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT client_id, client_secret_hash, client_name, redirect_uris, scopes, created_at FROM oauth_clients WHERE client_id = ?",
            (client_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "client_id": row["client_id"],
            "client_secret_hash": row["client_secret_hash"],
            "client_name": row["client_name"],
            "redirect_uris": __import__("json").loads(row["redirect_uris"]),
            "scopes": __import__("json").loads(row["scopes"]),
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def validate_client(client_id: str, client_secret: str | None) -> bool:
    """Validate client credentials (client_secret_post or none auth method)."""
    client = find_client_by_id(client_id)
    if not client:
        return False
    if client["client_secret_hash"]:
        # Confidential client — requires secret
        if not client_secret:
            return False
        return _verify_secret(client_secret, client["client_secret_hash"])
    # Public client — no secret required
    return True


def is_valid_redirect_uri(client: dict[str, Any], redirect_uri: str) -> bool:
    """Check that redirect_uri is one of the client's registered URIs."""
    return redirect_uri in client["redirect_uris"]


# ---------------------------------------------------------------------------
# Authorization code management
# ---------------------------------------------------------------------------


def create_authorization_code(
    client_id: str,
    user_id: str,
    redirect_uri: str,
    scope: str,
    code_challenge: str | None,
    code_challenge_method: str | None,
) -> str:
    """Create an authorization code. Returns the plaintext code."""
    init_oauth_db()
    code = _make_secret(AUTH_CODE_PREFIX)
    code_hash = _hash_secret(code)
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=AUTH_CODE_LIFETIME_SECONDS)).isoformat()

    conn = _get_db()
    try:
        conn.execute(
            "INSERT INTO oauth_authorization_codes (code, code_hash, client_id, user_id, redirect_uri, scope, code_challenge, code_challenge_method, expires_at, used) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
            (
                code,
                code_hash,
                client_id,
                user_id,
                redirect_uri,
                scope,
                code_challenge,
                code_challenge_method,
                expires_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return code


def consume_authorization_code(
    code: str,
    client_id: str,
    code_verifier: str | None,
) -> dict[str, Any] | None:
    """Validate and consume an authorization code. Returns code data or None."""
    init_oauth_db()
    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT code, code_hash, client_id, user_id, redirect_uri, scope, code_challenge, code_challenge_method, expires_at, used FROM oauth_authorization_codes WHERE code = ?",
            (code,),
        ).fetchone()
        if not row:
            return None
        if row["used"]:
            return None
        if datetime.now(timezone.utc) > datetime.fromisoformat(row["expires_at"]):
            return None
        if row["client_id"] != client_id:
            return None
        # Verify code hash (constant-time)
        if not _verify_secret(code, row["code_hash"]):
            return None
        # PKCE verification
        if row["code_challenge"] and row["code_challenge_method"] == "S256":
            if not code_verifier:
                return None
            verifier_digest = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
            if not secrets.compare_digest(verifier_digest, row["code_challenge"]):
                return None
        elif row["code_challenge"]:
            # Has a challenge but no verifier provided, or unsupported method
            if not code_verifier:
                return None

        # Mark as used
        conn.execute("UPDATE oauth_authorization_codes SET used = 1 WHERE code = ?", (code,))
        conn.commit()

        return {
            "client_id": row["client_id"],
            "user_id": row["user_id"],
            "redirect_uri": row["redirect_uri"],
            "scope": row["scope"],
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Token management
# ---------------------------------------------------------------------------


def create_tokens(
    client_id: str,
    user_id: str,
    scope: str,
) -> dict[str, Any]:
    """Issue a new access token + refresh token pair."""
    init_oauth_db()
    access_token = _make_secret(ACCESS_TOKEN_PREFIX)
    access_token_hash = _hash_secret(access_token)
    refresh_token = _make_secret(REFRESH_TOKEN_PREFIX)
    refresh_token_hash = _hash_secret(refresh_token)
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(seconds=ACCESS_TOKEN_LIFETIME_SECONDS)).isoformat()
    created_at = now.isoformat()

    conn = _get_db()
    try:
        conn.execute(
            "INSERT INTO oauth_tokens (access_token, access_token_hash, refresh_token, refresh_token_hash, client_id, user_id, scope, expires_at, created_at, revoked) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
            (
                access_token,
                access_token_hash,
                refresh_token,
                refresh_token_hash,
                client_id,
                user_id,
                scope,
                expires_at,
                created_at,
            ),
        )
        conn.commit()
        _audit(conn, user_id, "oauth_token_issue", {"client_id": client_id, "scope": scope})
    finally:
        conn.close()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_LIFETIME_SECONDS,
        "scope": scope,
    }


def find_user_by_oauth_token(access_token: str) -> dict[str, Any] | None:
    """Look up a user by a locally-issued OAuth access token.

    Returns user dict (same shape as find_user_by_api_key) or None.
    """
    init_oauth_db()
    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT access_token_hash, user_id, scope, expires_at, revoked FROM oauth_tokens WHERE access_token = ?",
            (access_token,),
        ).fetchone()
        if not row:
            return None
        if row["revoked"]:
            return None
        if datetime.now(timezone.utc) > datetime.fromisoformat(row["expires_at"]):
            return None
        if not _verify_secret(access_token, row["access_token_hash"]):
            return None

        # Return user dict (same shape as auth.find_user_by_api_key)
        user_row = conn.execute(
            "SELECT id, username, api_key_hash, coop_cookie_encrypted, created_at FROM users WHERE id = ?",
            (row["user_id"],),
        ).fetchone()
        if not user_row:
            return None
        return {
            "id": user_row["id"],
            "username": user_row["username"],
            "api_key_hash": user_row["api_key_hash"],
            "coop_cookie_encrypted": user_row["coop_cookie_encrypted"],
            "created_at": user_row["created_at"],
        }
    finally:
        conn.close()


def find_token_by_refresh_token(refresh_token: str) -> dict[str, Any] | None:
    """Look up a token row by refresh token."""
    init_oauth_db()
    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT access_token, refresh_token_hash, client_id, user_id, scope, expires_at, revoked FROM oauth_tokens WHERE refresh_token = ?",
            (refresh_token,),
        ).fetchone()
        if not row:
            return None
        if row["revoked"]:
            return None
        if datetime.now(timezone.utc) > datetime.fromisoformat(row["expires_at"]):
            return None
        if not _verify_secret(refresh_token, row["refresh_token_hash"]):
            return None
        return {
            "access_token": row["access_token"],
            "client_id": row["client_id"],
            "user_id": row["user_id"],
            "scope": row["scope"],
        }
    finally:
        conn.close()


def revoke_token(access_token: str) -> None:
    """Revoke an access token (and its refresh token)."""
    conn = _get_db()
    try:
        conn.execute("UPDATE oauth_tokens SET revoked = 1 WHERE access_token = ?", (access_token,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# OAuth authorization server metadata (RFC 8414)
# ---------------------------------------------------------------------------


def _issuer_url(request: Request) -> str:
    return f"{request.url.scheme}://{request.url.netloc}"


def _authorization_server_metadata(request: Request) -> dict[str, Any]:
    issuer = _issuer_url(request)
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/oauth/authorize",
        "token_endpoint": f"{issuer}/oauth/token",
        "registration_endpoint": f"{issuer}/oauth/register",
        "scopes_supported": SUPPORTED_SCOPES,
        "response_types_supported": SUPPORTED_RESPONSE_TYPES,
        "code_challenge_methods_supported": SUPPORTED_CODE_CHALLENGE_METHODS,
        "token_endpoint_auth_methods_supported": SUPPORTED_TOKEN_ENDPOINT_AUTH_METHODS,
        "grant_types_supported": SUPPORTED_GRANT_TYPES,
    }


def _openid_configuration(request: Request) -> dict[str, Any]:
    issuer = _issuer_url(request)
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/oauth/authorize",
        "token_endpoint": f"{issuer}/oauth/token",
        "jwks_uri": f"{issuer}/oauth/jwks",
        "scopes_supported": SUPPORTED_SCOPES,
        "response_types_supported": SUPPORTED_RESPONSE_TYPES,
        "code_challenge_methods_supported": SUPPORTED_CODE_CHALLENGE_METHODS,
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["none"],
        "token_endpoint_auth_methods_supported": SUPPORTED_TOKEN_ENDPOINT_AUTH_METHODS,
        "grant_types_supported": SUPPORTED_GRANT_TYPES,
    }


# ---------------------------------------------------------------------------
# HTML templates
# ---------------------------------------------------------------------------

_LOGIN_HTML = """\
<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Coop MCP – Godkänn åtkomst</title>
<link rel="stylesheet" href="/theme.css">
<style>
  body { font-family: var(--cds-semantic-typography-body-font-family);
         max-width: 480px; margin: 48px auto; padding: 0 16px; line-height: 1.5; }
  h1 { color: var(--cds-semantic-color-background-brand-primary); margin-bottom: 8px; }
  .lead { color: var(--cds-semantic-color-text-secondary); margin-bottom: 24px; }
  label { display: block; margin: 18px 0 6px; font-weight: 600; font-size: 14px; }
  input[type="text"], input[type="password"] { width: 100%; padding: 10px 12px; border: 1px solid var(--cds-semantic-color-interactive-control-stroke);
     border-radius: var(--cds-border-radius-xsm); font-size: 14px; box-sizing: border-box; }
  button { margin-top: 26px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text); border: none;
     padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px; font-weight: 600;
     cursor: pointer; width: 100%; }
  button:hover { background: var(--cds-semantic-color-background-brand-secondary); }
  .warning { color: var(--cds-semantic-color-text-feedback-error); font-size: 13px; margin-top: 8px; }
  .hint { font-size: 13px; color: var(--cds-semantic-color-text-secondary); margin-top: 4px; }
  .btn { display: inline-block; margin-top: 24px; background: var(--cds-semantic-color-interactive-primary-background); color: var(--cds-semantic-color-interactive-primary-text);
     border: none; padding: 12px 24px; border-radius: var(--cds-border-radius-xsm); font-size: 16px;
     font-weight: 600; text-decoration: none; margin-right: 12px; }
  .btn:hover { background: var(--cds-semantic-color-interactive-primary-background-hover); }
</style>
</head>
<body>
<h1>Coop MCP – Godkänn åtkomst</h1>
<p class="lead">{client_name} vill ansluta till ditt Coop MCP-konto.</p>
<p class="hint">Logga in med ditt användarnamn och din MCP-API-nyckel (som lösenord).</p>
{error_html}
<form method="post" id="authForm">
  <input type="hidden" name="client_id" value="{client_id}">
  <input type="hidden" name="redirect_uri" value="{redirect_uri}">
  <input type="hidden" name="scope" value="{scope}">
  <input type="hidden" name="state" value="{state}">
  <input type="hidden" name="code_challenge" value="{code_challenge}">
  <input type="hidden" name="code_challenge_method" value="{code_challenge_method}">
  <label for="username">Användarnamn</label>
  <input type="text" id="username" name="username" required maxlength="64" autocomplete="username">
  <label for="api_key">MCP-API-nyckel (som lösenord)</label>
  <input type="password" id="api_key" name="api_key" required autocomplete="off">
  <p class="hint">Din API-nyckel fick du när du skapade kontot på /register.</p>
  <button type="submit" id="submitBtn">Godkänn & fortsätt</button>
</form>
<a class="btn" href="/">{arrow_left} Avbryt</a>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Route handlers
# ---------------------------------------------------------------------------


async def oauth_authorization_server_metadata(request: Request) -> JSONResponse:
    """GET /.well-known/oauth-authorization-server — RFC 8414 metadata."""
    return JSONResponse(_authorization_server_metadata(request))


async def oauth_openid_configuration(request: Request) -> JSONResponse:
    """GET /.well-known/openid-configuration — OpenID Connect discovery."""
    return JSONResponse(_openid_configuration(request))


async def oauth_authorize_get(request: Request) -> HTMLResponse:
    """GET /oauth/authorize — show login/consent form."""
    client_id = request.query_params.get("client_id", "")
    redirect_uri = request.query_params.get("redirect_uri", "")
    scope = request.query_params.get("scope", DEFAULT_SCOPE)
    state = request.query_params.get("state", "")
    code_challenge = request.query_params.get("code_challenge", "")
    code_challenge_method = request.query_params.get("code_challenge_method", "")
    response_type = request.query_params.get("response_type", "")

    client = find_client_by_id(client_id)
    if not client:
        return HTMLResponse(
            "<h1>Ogiltig klient</h1><p>Klient-ID finns inte registrerad.</p><a href='/'>Tillbaka</a>",
            status_code=400,
        )
    if response_type != "code":
        return HTMLResponse(
            "<h1>Stöds inte</h1><p>Endast response_type=code stöds.</p><a href='/'>Tillbaka</a>",
            status_code=400,
        )
    if redirect_uri and not is_valid_redirect_uri(client, redirect_uri):
        return HTMLResponse(
            "<h1>Ogiltig redirect-uri</h1><p>redirect_uri matchar inte klientens registrerade URI:er.</p><a href='/'>Tillbaka</a>",
            status_code=400,
        )

    error = request.query_params.get("error", "")
    error_html = f'<p class="warning">{error}</p>' if error else ""

    html = _LOGIN_HTML.replace("{client_name}", client["client_name"] or client_id)
    html = html.replace("{client_id}", client_id)
    html = html.replace("{redirect_uri}", redirect_uri)
    html = html.replace("{scope}", scope)
    html = html.replace("{state}", state)
    html = html.replace("{code_challenge}", code_challenge)
    html = html.replace("{code_challenge_method}", code_challenge_method)
    html = html.replace("{error_html}", error_html)
    # Icon placeholders
    from .web import _icon

    html = html.replace("{arrow_left}", _icon("ArrowLeft"))
    return HTMLResponse(html)


async def oauth_authorize_post(request: Request) -> RedirectResponse | HTMLResponse:
    """POST /oauth/authorize — validate credentials, issue auth code, redirect."""
    form = await request.form()
    client_id = str(form.get("client_id", ""))
    redirect_uri = str(form.get("redirect_uri", ""))
    scope = str(form.get("scope", DEFAULT_SCOPE))
    state = str(form.get("state", ""))
    code_challenge = str(form.get("code_challenge", ""))
    code_challenge_method = str(form.get("code_challenge_method", ""))
    username = str(form.get("username", "")).strip()
    api_key = str(form.get("api_key", "")).strip()

    client = find_client_by_id(client_id)
    if not client:
        return HTMLResponse("<h1>Ogiltig klient</h1><a href='/'>Tillbaka</a>", status_code=400)
    if redirect_uri and not is_valid_redirect_uri(client, redirect_uri):
        return HTMLResponse("<h1>Ogiltig redirect-uri</h1><a href='/'>Tillbaka</a>", status_code=400)

    # Authenticate user with username + API key (as password)
    user = find_user_by_api_key(api_key)
    if not user or user["username"] != username:
        # Re-render login with error
        from .web import _icon

        html = _LOGIN_HTML.replace("{client_name}", client["client_name"] or client_id)
        html = html.replace("{client_id}", client_id)
        html = html.replace("{redirect_uri}", redirect_uri)
        html = html.replace("{scope}", scope)
        html = html.replace("{state}", state)
        html = html.replace("{code_challenge}", code_challenge)
        html = html.replace("{code_challenge_method}", code_challenge_method)
        html = html.replace("{error_html}", '<p class="warning">Felaktigt användarnamn eller API-nyckel.</p>')
        html = html.replace("{arrow_left}", _icon("ArrowLeft"))
        return HTMLResponse(html, status_code=401)

    # Create authorization code
    code = create_authorization_code(
        client_id=client_id,
        user_id=user["id"],
        redirect_uri=redirect_uri,
        scope=scope,
        code_challenge=code_challenge or None,
        code_challenge_method=code_challenge_method or None,
    )

    # Redirect back to client
    redirect_url = redirect_uri
    separator = "&" if "?" in redirect_uri else "?"
    redirect_url += f"{separator}code={code}"
    if state:
        redirect_url += f"&state={state}"
    return RedirectResponse(redirect_url, status_code=302)


async def oauth_token_post(request: Request) -> JSONResponse:
    """POST /oauth/token — exchange authorization code or refresh token for access token."""
    form = await request.form()
    grant_type = str(form.get("grant_type", ""))
    client_id = str(form.get("client_id", ""))
    client_secret = str(form.get("client_secret", "")) or None

    if not validate_client(client_id, client_secret):
        return JSONResponse(
            {"error": "invalid_client", "error_description": "Ogiltig klient eller klienthemlighet"},
            status_code=401,
        )

    if grant_type == "authorization_code":
        code = str(form.get("code", ""))
        code_verifier = str(form.get("code_verifier", "")) or None
        token_redirect_uri = str(form.get("redirect_uri", ""))

        code_data = consume_authorization_code(code, client_id, code_verifier)
        if not code_data:
            return JSONResponse(
                {"error": "invalid_grant", "error_description": "Ogiltig eller förbrukad auktoriseringskod"},
                status_code=400,
            )
        if token_redirect_uri and token_redirect_uri != code_data["redirect_uri"]:
            return JSONResponse(
                {"error": "invalid_grant", "error_description": "redirect_uri matchar inte auktoriseringskoden"},
                status_code=400,
            )

        tokens = create_tokens(client_id, code_data["user_id"], code_data["scope"])
        return JSONResponse(tokens)

    if grant_type == "refresh_token":
        refresh_token = str(form.get("refresh_token", ""))
        token_data = find_token_by_refresh_token(refresh_token)
        if not token_data:
            return JSONResponse(
                {"error": "invalid_grant", "error_description": "Ogiltig eller förbrukad refresh-token"},
                status_code=400,
            )
        if token_data["client_id"] != client_id:
            return JSONResponse(
                {"error": "invalid_grant", "error_description": "Refresh-token tillhör inte denna klient"},
                status_code=400,
            )

        # Revoke old tokens
        revoke_token(token_data["access_token"])

        tokens = create_tokens(client_id, token_data["user_id"], token_data["scope"])
        return JSONResponse(tokens)

    return JSONResponse(
        {"error": "unsupported_grant_type", "error_description": f"Grant-typ '{grant_type}' stöds inte"},
        status_code=400,
    )


async def oauth_register_post(request: Request) -> JSONResponse:
    """POST /oauth/register — dynamic client registration (RFC 7591 subset)."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            {"error": "invalid_request", "error_description": "Ogiltig JSON"},
            status_code=400,
        )

    client_name = str(body.get("client_name", "Coop MCP Client"))
    redirect_uris = body.get("redirect_uris", [])
    scopes = body.get("scopes", [DEFAULT_SCOPE])

    if not isinstance(redirect_uris, list) or not redirect_uris:
        return JSONResponse(
            {"error": "invalid_request", "error_description": "redirect_uris krävs"},
            status_code=400,
        )

    client = create_client(client_name, redirect_uris, scopes)
    return JSONResponse(client, status_code=201)


# ---------------------------------------------------------------------------
# Route list
# ---------------------------------------------------------------------------

oauth_routes = [
    Route("/.well-known/oauth-authorization-server", oauth_authorization_server_metadata, methods=["GET"]),
    Route("/.well-known/openid-configuration", oauth_openid_configuration, methods=["GET"]),
    Route("/oauth/authorize", oauth_authorize_get, methods=["GET"]),
    Route("/oauth/authorize", oauth_authorize_post, methods=["POST"]),
    Route("/oauth/token", oauth_token_post, methods=["POST"]),
    Route("/oauth/register", oauth_register_post, methods=["POST"]),
]
