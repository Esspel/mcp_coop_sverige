"""Security helpers: URL allow-list and optional API-key middleware."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlparse

from .config import ALLOWED_COOP_DOMAINS, COOP_WEBSITE_BASE_URL

API_KEY_HEADER = "MCP-API-Key"


def is_allowed_coop_url(url: str) -> bool:
    """Return True if the URL points to a trusted Coop domain (or subdomain)."""
    try:
        parsed = urlparse(url)
    except (ValueError, TypeError):
        return False
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    host = parsed.hostname or ""
    for domain in ALLOWED_COOP_DOMAINS:
        if host == domain or host.endswith("." + domain):
            return True
    return False


def safe_coop_url(raw: object, fallback_id: object = None) -> str:
    """Validate an upstream-supplied URL before returning it to callers.

    - Relative paths (the common Coop shape, e.g. ``/recept/x/``) are joined to coop.se.
    - Absolute URLs are kept only if ``is_allowed_coop_url`` passes.
    - Anything else (foreign host, ``javascript:``/``data:`` schemes, CRLF) is
      replaced by a synthesized ``coop.se/recept/<id>`` URL when an id is known,
      otherwise an empty string. Never pass upstream URLs through unchecked.
    """
    fallback = f"{COOP_WEBSITE_BASE_URL}/recept/{fallback_id}" if fallback_id not in (None, "") else ""
    if not isinstance(raw, str) or not raw.strip():
        return fallback
    value = raw.strip()
    if any(c in value for c in ("\r", "\n", "\x00")):
        return fallback
    if value.startswith("/") and not value.startswith("//"):
        return f"{COOP_WEBSITE_BASE_URL}{value}"
    return value if is_allowed_coop_url(value) else fallback


if TYPE_CHECKING:
    from starlette.middleware.base import BaseHTTPMiddleware


def require_api_key(expected_key: str) -> type[BaseHTTPMiddleware]:
    """Create a Starlette BaseHTTPMiddleware enforcing the API key header."""
    from typing import Awaitable, Callable

    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request
    from starlette.responses import JSONResponse, Response

    class _APIKeyMiddleware(BaseHTTPMiddleware):
        async def dispatch(
            self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            if request.headers.get(API_KEY_HEADER) != expected_key:
                return JSONResponse(status_code=401, content={"error": "Unauthorized"})
            return await call_next(request)

    return _APIKeyMiddleware
