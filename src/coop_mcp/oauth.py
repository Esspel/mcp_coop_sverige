"""OAuth 2.0 Bearer token validation via introspection endpoint (RFC 7662).

Used as an alternative authentication method to MCP-API-Key. Clients send
``Authorization: Bearer <token>`` and the server validates the token against
the configured OAuth introspection endpoint. The introspection response's
``username`` (or ``sub``) must match an existing registered user.
"""

from __future__ import annotations

import httpx

from .config import OAUTH_CLIENT_ID, OAUTH_CLIENT_SECRET, OAUTH_INTROSPECTION_URL


async def introspect_token(token: str) -> dict | None:
    """Validate an OAuth Bearer token via introspection.

    Returns the introspection response dict (with ``active``, ``sub``,
    ``username``, etc.) if the token is active, or None if invalid or OAuth
    is not configured.
    """
    if not OAUTH_INTROSPECTION_URL:
        return None
    try:
        auth = (OAUTH_CLIENT_ID, OAUTH_CLIENT_SECRET) if OAUTH_CLIENT_ID else None
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                OAUTH_INTROSPECTION_URL,
                data={"token": token},
                auth=auth,
            )
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict) or not data.get("active"):
            return None
        return data
    except Exception:
        return None


def oauth_user_claim(introspection: dict) -> str | None:
    """Extract a user identifier from an introspection response.

    Prefers ``username``, falls back to ``sub``, then ``client_id``.
    """
    return introspection.get("username") or introspection.get("sub") or introspection.get("client_id")
