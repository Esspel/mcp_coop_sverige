"""Security helpers: URL allow-list and optional API-key middleware."""

from __future__ import annotations

from urllib.parse import urlparse

from .config import ALLOWED_COOP_DOMAINS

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


def require_api_key(expected_key: str):
    """Create a Starlette BaseHTTPMiddleware enforcing the API key header."""
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import JSONResponse

    class _APIKeyMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            if request.headers.get(API_KEY_HEADER) != expected_key:
                return JSONResponse(status_code=401, content={"error": "Unauthorized"})
            return await call_next(request)

    return _APIKeyMiddleware
