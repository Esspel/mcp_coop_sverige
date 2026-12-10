"""Security helpers: URL allow-list and optional API-key middleware."""

from __future__ import annotations

import unicodedata
from typing import TYPE_CHECKING
from urllib.parse import quote, urlparse

from .config import ALLOWED_COOP_DOMAINS, COOP_WEBSITE_BASE_URL, HEALTH_PATH, MCP_API_KEY_HEADER

API_KEY_HEADER = MCP_API_KEY_HEADER


def require_api_key_for_path(expected_key: str, protected_path: str) -> type[BaseHTTPMiddleware]:
    """Middleware factory: 401 unless header matches, on protected_path only.

    Exempt: /healthz (Docker healthcheck) and /ui/* + /assets/* (static widget
    assets; UI HTML itself is served as MCP resources over the protected
    transport). Empty expected_key never reaches here (caller skips).
    """
    import secrets
    from typing import Awaitable, Callable

    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request
    from starlette.responses import JSONResponse, Response

    def _norm(p: str) -> str:
        return p.rstrip("/") or "/"

    protected = _norm(protected_path)

    class _APIKeyMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
            path = _norm(request.url.path)
            if path == HEALTH_PATH or path.startswith("/ui") or path.startswith("/assets"):
                return await call_next(request)
            if path == protected or path.startswith(protected + "/"):
                given = request.headers.get(API_KEY_HEADER, "")
                if not secrets.compare_digest(given, expected_key):
                    return JSONResponse(status_code=401, content={"error": "Unauthorized"})
            return await call_next(request)

    return _APIKeyMiddleware


def _has_forbidden_chars(text: str) -> bool:
    """Controls (incl. DEL/C1), spaces, backslashes, and non-ASCII confusables
    are rejected: different parsers disagree on them (tab/newline stripping,
    '\\' as path separator, unicode dot lookalikes, bidi controls)."""
    for ch in text:
        if ord(ch) < 0x20 or ord(ch) == 0x7F or 0x80 <= ord(ch) <= 0x9F:
            return True
        if ch in " \t\\":
            return True
        if ord(ch) > 0x7F and unicodedata.category(ch).startswith("C"):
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


def require_api_key(expected_key: str, protected_path: str = "/mcp") -> type[BaseHTTPMiddleware]:
    """Backward-compatible alias for require_api_key_for_path."""
    return require_api_key_for_path(expected_key, protected_path)
