"""Configuration and shared constants for the Coop MCP server."""

from __future__ import annotations

import os
from dataclasses import dataclass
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

# Optional API key for the MCP endpoint (header: MCP-API-Key)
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

# Default subscription keys
DEFAULT_SUB_KEY: Final[str] = "3becf0ce306f41a1ae94077c16798187"
RECEIPT_SUB_KEY: Final[str] = "1859ada0cc7f4a60b6b9a60a60adc75d"


@dataclass(frozen=True)
class Config:
    """Runtime configuration loaded from environment variables."""

    coop_subscription_key: str
    mcp_api_key: str | None
    http_host: str
    http_port: int
    api_path: str
    session_cookie: str | None

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            coop_subscription_key=os.environ.get(
                "COOP_SUBSCRIPTION_KEY", "3becf0ce306f41a1ae94077c16798187"
            ),
            mcp_api_key=os.environ.get("MCP_API_KEY") or None,
            http_host=os.environ.get("MCP_HOST", "0.0.0.0"),
            http_port=int(os.environ.get("MCP_PORT", "8000")),
            api_path=os.environ.get("MCP_API_PATH", "/mcp"),
            session_cookie=os.environ.get("COOP_SESSION_COOKIE") or None,
        )

    def validate_coop_key(self) -> None:
        if not self.coop_subscription_key:
            raise RuntimeError("COOP_SUBSCRIPTION_KEY is not set")


def load_config() -> Config:
    """Load configuration from environment variables."""
    return Config.from_env()
