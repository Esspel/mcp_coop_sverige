"""Security helpers: URL allow-list, per-user API-key authentication, rate limiting, and secure error handling.

The middleware replaces the old single shared MCP_API_KEY model. On each
request to the MCP path it:

1. Reads ``MCP-API-Key`` from the header.
2. Applies per-IP rate limiting (DoS mitigation).
3. Looks up the user by PBKDF2-hashed API key (Authentication).
4. Binds the user + their Coop cookie to the current async context via
   contextvars (Authorization + Confidentiality: User A's client only ever
   sends User A's cookie to Coop — no cross-user leakage).
5. Creates a per-request ``CoopAsyncClient`` with the user's decrypted cookie.
6. Cleans up (closes client, resets contextvars) after the request.

/healthz and /ui assets remain exempt (Availability).

All error responses are generic (no internals leaked) per the SlowMist MCP
Security Checklist error-handling item.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .auth import (
    find_user_by_api_key,
    find_user_by_oauth_sub,
    get_user_cookie,
    reset_current_client,
    reset_current_user,
    set_current_client,
    set_current_user,
)
from .config import ALLOWED_COOP_DOMAINS, HEALTH_PATH, MCP_API_KEY_HEADER
from .coop_api import CoopAsyncClient
from .oauth import introspect_token, oauth_user_claim
from .oauth_server import find_user_by_oauth_token

API_KEY_HEADER = MCP_API_KEY_HEADER

# ---------------------------------------------------------------------------
# Per-IP rate limiting for the MCP endpoint (DoS mitigation)
# ---------------------------------------------------------------------------

_MCP_RATE_LIMIT_WINDOW = 60  # seconds
_MCP_RATE_LIMIT_MAX = 120  # requests per window per IP
_mcp_rate_buckets: dict[str, list[float]] = {}


def _check_mcp_rate_limit(ip: str) -> bool:
    now = time.time()
    bucket = _mcp_rate_buckets.setdefault(ip, [])
    bucket[:] = [t for t in bucket if now - t < _MCP_RATE_LIMIT_WINDOW]
    if len(bucket) >= _MCP_RATE_LIMIT_MAX:
        return False
    bucket.append(now)
    return True


# ---------------------------------------------------------------------------
# Generic error responses (never leak internals)
# ---------------------------------------------------------------------------


def _unauthorized(detail: str = "Invalid or missing MCP-API-Key") -> JSONResponse:
    return JSONResponse(status_code=401, content={"error": detail})


def _rate_limited() -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"error": "Too many requests — slow down and try again later"},
    )


def require_user_auth_for_path(protected_path: str) -> type[BaseHTTPMiddleware]:
    """Middleware factory: per-user API-key auth + rate limiting on protected_path."""

    def _norm(p: str) -> str:
        return p.rstrip("/") or "/"

    protected = _norm(protected_path)

    class _UserAuthMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
            path = _norm(request.url.path)

            # Exempt paths stay open (healthcheck, static UI assets).
            if path == HEALTH_PATH or path.startswith("/ui") or path.startswith("/assets"):
                return await call_next(request)

            # Protect the MCP endpoint path.
            if path == protected or path.startswith(protected + "/"):
                client_ip = request.client.host if request.client else "unknown"
                if not _check_mcp_rate_limit(client_ip):
                    return _rate_limited()

                given = request.headers.get(API_KEY_HEADER, "")
                user = None
                if given:
                    user = find_user_by_api_key(given)
                if user is None:
                    # Fall back to OAuth 2.0 Bearer token (Authorization: Bearer <token>).
                    # The same key value works either as MCP-API-Key or as a Bearer token.
                    auth_header = request.headers.get("Authorization", "")
                    if auth_header.startswith("Bearer "):
                        token = auth_header[7:].strip()
                        # 1. Try locally-issued OAuth token (from /oauth/token).
                        user = find_user_by_oauth_token(token)
                        # 2. Try OAuth introspection (if OAUTH_INTROSPECTION_URL configured).
                        if user is None:
                            introspection = await introspect_token(token)
                            if introspection is not None:
                                sub = oauth_user_claim(introspection)
                                if sub:
                                    user = find_user_by_oauth_sub(sub)
                        # 3. If OAuth didn't resolve it, treat the token itself as an API key.
                        if user is None:
                            user = find_user_by_api_key(token)
                if user is None:
                    return _unauthorized()

                # Bind user to this request's async context (isolation).
                cookie = get_user_cookie(user["id"])
                client = CoopAsyncClient(session_cookie=cookie or "")

                token_user = set_current_user(user)
                token_client = set_current_client(client)
                request.state.user_id = user["id"]
                request.state.username = user["username"]

                try:
                    response = await call_next(request)
                finally:
                    reset_current_user(token_user)
                    reset_current_client(token_client)
                    await client.close()

                return response

            return await call_next(request)

    return _UserAuthMiddleware


def _has_forbidden_chars(text: str) -> bool:
    """Controls (incl. DEL/C1), spaces, backslashes, and non-ASCII confusables
    are rejected: different parsers disagree on them (tab/newline stripping,
    '\\' as path separator, unicode dot lookalikes, bidi controls)."""
    for ch in text:
        if ord(ch) < 0x20 or ord(ch) == 0x7F or 0x80 <= ord(ch) <= 0x9F:
            return True
        if ch in " \t\\":
            return True
        if ord(ch) > 0x7F and __import__("unicodedata").category(ch).startswith("C"):
            return True
    return False


def is_allowed_coop_url(url: str) -> bool:
    """Return True iff parsed host is exactly an allowed Coop host.

    Strict on purpose (parser-differential SSRF/phishing): requires http(s),
    no credentials, no port, no backslash/control/space chars anywhere, no
    non-ASCII in scheme/host, and the *parsed* hostname must be an exact
    allow-listed host (``urlparse`` already splits userinfo, so
    ``https://www.coop.se@evil.example/`` parses to host ``evil.example`` and
    is rejected; ``www.coop.se.evil.example`` fails the exact match).
    """
    if not isinstance(url, str) or not url:
        return False
    if _has_forbidden_chars(url):
        return False
    try:
        from urllib.parse import urlparse

        parsed = urlparse(url)
    except (ValueError, TypeError):
        return False
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    scheme_host = parsed.scheme + "://" + parsed.netloc
    if any(ord(c) > 0x7F for c in scheme_host):
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    try:
        if parsed.port is not None:
            return False
    except ValueError:
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    return host in ALLOWED_COOP_DOMAINS


def safe_coop_url(raw: object, fallback_id: object = None) -> str:
    """Validate an upstream-supplied URL before returning it to callers.

    - Relative paths (the common Coop shape, e.g. ``/recept/x/``) are joined to coop.se.
    - Absolute URLs are kept only if ``is_allowed_coop_url`` passes.
    - Anything else (foreign host, ``javascript:``/``data:`` schemes, CRLF) is
      replaced by a synthesized ``coop.se/recept/<id>`` URL when an id is known,
      otherwise an empty string. Never pass upstream URLs through unchecked.
    """
    from urllib.parse import quote, urlparse

    from .config import COOP_WEBSITE_BASE_URL

    # Fallback id is quoted as a single path segment: a hostile id
    # ("../..", "x?y#z", "a/b") can never alter scheme/host/path structure.
    fallback = f"{COOP_WEBSITE_BASE_URL}/recept/{quote(str(fallback_id), safe='')}" if fallback_id not in (None, "") else ""
    if not isinstance(raw, str) or not raw.strip():
        return fallback
    value = raw.strip()
    if _has_forbidden_chars(value):
        return fallback
    if value.startswith("/") and not value.startswith("//"):
        # Reject dot-segments that could rewrite the path when resolved elsewhere.
        if any(seg in (".", "..") for seg in value.split("/")):
            return fallback
        return f"{COOP_WEBSITE_BASE_URL}{value}"
    if not is_allowed_coop_url(value):
        return fallback
    # Rebuild from parsed parts so the returned string is exactly what was
    # validated (no userinfo tricks, no smuggled whitespace/backslashes).
    parsed = urlparse(value)
    rebuilt = f"{parsed.scheme}://{(parsed.hostname or '').lower()}{parsed.path or '/'}"
    if parsed.query:
        rebuilt += f"?{parsed.query}"
    if parsed.fragment:
        rebuilt += f"#{parsed.fragment}"
    return rebuilt


if TYPE_CHECKING:
    from starlette.middleware.base import BaseHTTPMiddleware
