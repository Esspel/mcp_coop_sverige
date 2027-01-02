"""Tests for the OAuth 2.0 Authorization Server (RFC 6749, RFC 7636, RFC 8414)."""

import secrets

from starlette.testclient import TestClient


def _client_with_env(monkeypatch, **env):
    """Build a TestClient with the given env vars, reloading the app module."""
    for k, v in env.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    import importlib

    import coop_mcp.main as main_mod

    importlib.reload(main_mod)
    return TestClient(main_mod.build_app(), raise_server_exceptions=False)


# --------------------------------------------------------------------- well-known


def test_oauth_authorization_server_metadata(monkeypatch):
    """RFC 8414 authorization server metadata endpoint."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.get("/.well-known/oauth-authorization-server")
    assert r.status_code == 200
    data = r.json()
    assert data["issuer"] == "http://testserver"
    assert data["authorization_endpoint"] == "http://testserver/oauth/authorize"
    assert data["token_endpoint"] == "http://testserver/oauth/token"
    assert data["registration_endpoint"] == "http://testserver/oauth/register"
    assert "mcp" in data["scopes_supported"]
    assert data["response_types_supported"] == ["code"]
    assert "S256" in data["code_challenge_methods_supported"]
    assert "authorization_code" in data["grant_types_supported"]
    assert "refresh_token" in data["grant_types_supported"]


def test_oauth_openid_configuration(monkeypatch):
    """OpenID Connect discovery endpoint."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.get("/.well-known/openid-configuration")
    assert r.status_code == 200
    data = r.json()
    assert data["issuer"] == "http://testserver"
    assert data["authorization_endpoint"] == "http://testserver/oauth/authorize"
    assert data["token_endpoint"] == "http://testserver/oauth/token"
    assert data["subject_types_supported"] == ["public"]


def test_oauth_protected_resource_points_to_issuer(monkeypatch):
    """RFC 9728 protected resource metadata lists the auth server as issuer."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.get("/.well-known/oauth-protected-resource")
    assert r.status_code == 200
    data = r.json()
    assert data["resource"] == "http://testserver/mcp"
    assert data["authorization_servers"] == ["http://testserver"]


# --------------------------------------------------------------------- client registration


def test_oauth_register_client(monkeypatch):
    """Dynamic client registration (RFC 7591 subset)."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.post(
        "/oauth/register",
        json={
            "client_name": "Test MCP Client",
            "redirect_uris": ["http://localhost:3000/callback"],
            "scopes": ["mcp"],
        },
    )
    assert r.status_code == 201
    data = r.json()
    assert data["client_id"].startswith("coop_client_")
    assert data["client_secret"].startswith("cs_coop_")
    assert data["client_name"] == "Test MCP Client"
    assert data["redirect_uris"] == ["http://localhost:3000/callback"]
    assert data["scopes"] == ["mcp"]


def test_oauth_register_client_missing_redirect_uris(monkeypatch):
    """Client registration requires redirect_uris."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.post("/oauth/register", json={"client_name": "Test"})
    assert r.status_code == 400


# --------------------------------------------------------------------- authorize endpoint


def test_oauth_authorize_get_unknown_client(monkeypatch):
    """GET /oauth/authorize with unknown client_id returns 400."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.get("/oauth/authorize?client_id=unknown_client")
    assert r.status_code == 400


def test_oauth_authorize_get_missing_client_id(monkeypatch):
    """GET /oauth/authorize without client_id returns 400 (unknown client)."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.get("/oauth/authorize")
    assert r.status_code == 400


def test_oauth_authorize_flow(monkeypatch):
    """Full authorize flow: register client, login, get code, exchange for token."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")

    # Register an OAuth client
    reg = c.post(
        "/oauth/register",
        json={
            "client_name": "Test Client",
            "redirect_uris": ["http://localhost:3000/callback"],
        },
    )
    assert reg.status_code == 201
    client_id = reg.json()["client_id"]
    client_secret = reg.json()["client_secret"]

    # GET authorize shows login form
    r = c.get(f"/oauth/authorize?client_id={client_id}&response_type=code&redirect_uri=http://localhost:3000/callback&scope=mcp&state=abc123")
    assert r.status_code == 200
    assert "Godkänn åtkomst" in r.text

    # First, register a user so we have credentials
    from coop_mcp.auth import create_user

    username = f"oauth_test_user_{secrets.token_hex(4)}"
    user_id, api_key = create_user(username, "")

    # POST authorize with valid credentials → redirect with code
    r = c.post(
        "/oauth/authorize",
        data={
            "client_id": client_id,
            "redirect_uri": "http://localhost:3000/callback",
            "scope": "mcp",
            "state": "abc123",
            "code_challenge": "",
            "code_challenge_method": "",
            "username": username,
            "api_key": api_key,
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    location = r.headers["location"]
    assert "http://localhost:3000/callback" in location
    assert "code=" in location
    assert "state=abc123" in location

    # Extract the code from the redirect URL
    from urllib.parse import parse_qs, urlparse

    parsed = urlparse(location)
    params = parse_qs(parsed.query)
    code = params["code"][0]

    # Exchange code for token
    r = c.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "http://localhost:3000/callback",
            "client_id": client_id,
            "client_secret": client_secret,
        },
    )
    assert r.status_code == 200
    token_data = r.json()
    assert token_data["token_type"] == "Bearer"
    assert token_data["access_token"].startswith("at_coop_")
    assert token_data["refresh_token"].startswith("rt_coop_")
    assert token_data["expires_in"] == 3600
    assert token_data["scope"] == "mcp"

    access_token = token_data["access_token"]

    # Use the access token as Bearer on /mcp → should authenticate (401 means no valid user cookie,
    # but 401 from middleware means auth failed; 200/400 from MCP means auth passed)
    # Since the user has no Coop cookie, the MCP call will fail downstream, but auth should pass.
    r = c.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
    )
    # Auth passes (not 401), MCP returns method-not-found or similar (not 401)
    assert r.status_code != 401, f"Expected auth to pass, got {r.status_code}: {r.text}"


def test_oauth_authorize_invalid_credentials(monkeypatch):
    """POST /oauth/authorize with wrong credentials returns 401."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")

    reg = c.post(
        "/oauth/register",
        json={"client_name": "Test", "redirect_uris": ["http://localhost:3000/callback"]},
    )
    client_id = reg.json()["client_id"]

    r = c.post(
        "/oauth/authorize",
        data={
            "client_id": client_id,
            "redirect_uri": "http://localhost:3000/callback",
            "scope": "mcp",
            "state": "abc123",
            "code_challenge": "",
            "code_challenge_method": "",
            "username": "nonexistent_user",
            "api_key": "wrong_key",
        },
        follow_redirects=False,
    )
    assert r.status_code == 401


def test_oauth_token_invalid_client(monkeypatch):
    """POST /oauth/token with invalid client returns 401."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")
    r = c.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": "fake_code",
            "client_id": "unknown_client",
            "client_secret": "wrong_secret",
        },
    )
    assert r.status_code == 401


def test_oauth_token_invalid_code(monkeypatch):
    """POST /oauth/token with invalid code returns 400."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")

    reg = c.post(
        "/oauth/register",
        json={"client_name": "Test", "redirect_uris": ["http://localhost:3000/callback"]},
    )
    client_id = reg.json()["client_id"]
    client_secret = reg.json()["client_secret"]

    r = c.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": "fake_code",
            "client_id": client_id,
            "client_secret": client_secret,
        },
    )
    assert r.status_code == 400


def test_oauth_token_refresh(monkeypatch):
    """Refresh token grant issues a new access token."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")

    from coop_mcp.auth import create_user

    username = f"refresh_test_user_{secrets.token_hex(4)}"
    user_id, api_key = create_user(username, "")

    reg = c.post(
        "/oauth/register",
        json={"client_name": "Test", "redirect_uris": ["http://localhost:3000/callback"]},
    )
    client_id = reg.json()["client_id"]
    client_secret = reg.json()["client_secret"]

    # Get initial tokens via authorize flow
    r = c.get(f"/oauth/authorize?client_id={client_id}&response_type=code&redirect_uri=http://localhost:3000/callback")
    assert r.status_code == 200

    r = c.post(
        "/oauth/authorize",
        data={
            "client_id": client_id,
            "redirect_uri": "http://localhost:3000/callback",
            "scope": "mcp",
            "state": "state1",
            "code_challenge": "",
            "code_challenge_method": "",
            "username": username,
            "api_key": api_key,
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    from urllib.parse import parse_qs, urlparse

    code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]

    r = c.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "http://localhost:3000/callback",
            "client_id": client_id,
            "client_secret": client_secret,
        },
    )
    assert r.status_code == 200
    tokens = r.json()
    refresh_token = tokens["refresh_token"]

    # Refresh
    r = c.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        },
    )
    assert r.status_code == 200
    new_tokens = r.json()
    assert new_tokens["access_token"] != tokens["access_token"]
    assert new_tokens["refresh_token"] != tokens["refresh_token"]


# --------------------------------------------------------------------- middleware: local OAuth token validation


def test_middleware_accepts_local_oauth_bearer_token(monkeypatch):
    """Middleware validates locally-issued OAuth Bearer tokens (not just external introspection)."""
    c = _client_with_env(monkeypatch, MCP_API_PATH="/mcp")

    from coop_mcp.auth import create_user

    username = f"middleware_oauth_user_{secrets.token_hex(4)}"
    user_id, api_key = create_user(username, "")

    reg = c.post(
        "/oauth/register",
        json={"client_name": "Test", "redirect_uris": ["http://localhost:3000/callback"]},
    )
    client_id = reg.json()["client_id"]
    client_secret = reg.json()["client_secret"]

    # Get a token via the OAuth flow
    r = c.post(
        "/oauth/authorize",
        data={
            "client_id": client_id,
            "redirect_uri": "http://localhost:3000/callback",
            "scope": "mcp",
            "state": "s",
            "code_challenge": "",
            "code_challenge_method": "",
            "username": username,
            "api_key": api_key,
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    from urllib.parse import parse_qs, urlparse

    code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]

    r = c.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "http://localhost:3000/callback",
            "client_id": client_id,
            "client_secret": client_secret,
        },
    )
    assert r.status_code == 200
    access_token = r.json()["access_token"]

    # Use the token on /mcp — auth should pass (not 401)
    r = c.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
    )
    assert r.status_code != 401, f"Expected auth to pass for local OAuth token, got {r.status_code}: {r.text}"
