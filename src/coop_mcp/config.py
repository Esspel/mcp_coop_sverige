"""Configuration and shared constants for the Coop MCP server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Final

# Coop search API configuration
COOP_API_BASE_URL = "https://external.api.coop.se"
COOP_SEARCH_PATH = "/personalization/search/recipes"
COOP_API_VERSION = "v1"

# Coop recipe detail API (serves full recipes by id, same subscription key)
COOP_RECIPE_API_BASE_URL = "https://proxy.api.coop.se/external/recipe"
COOP_RECIPE_API_VERSION = "v1"

# Base URL for the public Coop website. The search API returns recipe 'url'
# fields as relative paths (e.g. '/recept/...') that need this base to
# become fetchable absolute URLs.
COOP_WEBSITE_BASE_URL = "https://www.coop.se"

# Name of the Coop session cookie users submit at registration.
COOKIE_NAME = ".AspNetCore.Cookies"

# HTTP client defaults
HTTP_TIMEOUT: float = 15.0
MAX_RETRIES: int = 2
RETRY_BACKOFF_SECONDS: float = 1.0

# Query / result size limits
MAX_QUERY_LENGTH = 200
MAX_CATEGORIES = 10
MAX_CATEGORIES_LENGTH = 50
MAX_LIMIT = 50
MIN_LIMIT = 1

# MCP-API-Key header used for per-user authentication of the MCP endpoint.
MCP_API_KEY_HEADER = "MCP-API-Key"

# Allowed Coop domains for URL validation
ALLOWED_COOP_DOMAINS = [
    "coop.se",
    "www.coop.se",
    "api.coop.se",
    "external.api.coop.se",
    "proxy.api.coop.se",
]

# Health endpoint path
HEALTH_PATH = "/healthz"

# Shopping Lists API configuration
SHOPPING_LIST_BASE = "https://proxy.api.coop.se/digital/shoppinglist"

# Personal Offers API configuration
PERSONAL_OFFERS_BASE = "https://external.api.coop.se/dke/offers"

# Store API configuration
STORE_BASE = "https://proxy.api.coop.se/external/store"
STORE_SUB_KEY: Final[str] = "f3f6b13120404943b4258d17a9cdf45a"
RECIPE_SUB_KEY: Final[str] = "a1b2c3d4e5f6g7h8i9j0"

# Default subscription keys (used internally by coop-api library)
DEFAULT_SUB_KEY: Final[str] = "3becf0ce306f41a1ae94077c16798187"
RECEIPT_SUB_KEY: Final[str] = "1859ada0cc7f4a60b6b9a60a60adc75d"

# ---------------------------------------------------------------------------
# Per-user auth configuration (replaces single shared COOP_SESSION_COOKIE /
# MCP_API_KEY model)
# ---------------------------------------------------------------------------

# SQLite database path for user accounts + audit log.
USERS_DB_PATH = str(Path.home() / ".coop_mcp" / "users.db")

# Fernet key (base64) used to encrypt Coop cookies at rest. Required — without
# it cookies cannot be stored safely. Generate:
#   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
ENCRYPTION_KEY: str | None = os.environ.get("COOP_ENCRYPTION_KEY") or None

# ---------------------------------------------------------------------------
# OAuth 2.0 Bearer token authentication (alternative to MCP-API-Key).
# When OAUTH_INTROSPECTION_URL is set, clients may authenticate with
# ``Authorization: Bearer <token>`` instead of ``MCP-API-Key: <key>``.
# Tokens are validated via OAuth introspection (RFC 7662). The introspection
# response's ``username`` (or ``sub``) must match an existing registered user.
# ---------------------------------------------------------------------------
OAUTH_INTROSPECTION_URL: str | None = os.environ.get("OAUTH_INTROSPECTION_URL") or None
OAUTH_CLIENT_ID: str | None = os.environ.get("OAUTH_CLIENT_ID") or None
OAUTH_CLIENT_SECRET: str | None = os.environ.get("OAUTH_CLIENT_SECRET") or None

# Hidden admin page code. If set, users who discover the admin easter egg
# (click top-right corner 5 times) must enter this code to manage accounts.
# Logged to stdout at startup so it can be retrieved from docker logs.
ADMIN_CODE: str | None = os.environ.get("ADMIN_CODE") or None


@dataclass(frozen=True)
class Config:
    """Runtime configuration loaded from environment variables."""

    http_host: str
    http_port: int
    api_path: str

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            http_host=os.environ.get("MCP_HOST", "0.0.0.0"),
            http_port=int(os.environ.get("MCP_PORT", "8000")),
            api_path=os.environ.get("MCP_API_PATH", "/mcp"),
        )


def load_config() -> Config:
    """Load configuration from environment variables."""
    return Config.from_env()
