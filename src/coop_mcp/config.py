"""Configuration and shared constants for the Coop MCP server."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

# Coop search API configuration
COOP_API_BASE_URL = "https://external.api.coop.se"
COOP_SEARCH_PATH = "/personalization/search/recipes"
COOP_API_VERSION = "v1"

# Allowed domains for fetching recipe pages (Coop only).
ALLOWED_COOP_DOMAINS: tuple[str, ...] = ("coop.se", "coopen.se")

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

# Health endpoint path
HEALTH_PATH = "/healthz"


@dataclass(frozen=True)
class Config:
    """Runtime configuration loaded from environment variables."""

    coop_subscription_key: str | None
    mcp_api_key: str | None
    http_host: str
    http_port: int
    api_path: str

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            coop_subscription_key=os.environ.get("COOP_SUBSCRIPTION_KEY") or None,
            mcp_api_key=os.environ.get("MCP_API_KEY") or None,
            http_host=os.environ.get("MCP_HOST", "0.0.0.0"),
            http_port=int(os.environ.get("MCP_PORT", "8000")),
            api_path=os.environ.get("MCP_API_PATH", "/mcp"),
        )

    @property
    def coop_api_url(self) -> str:
        return f"{COOP_API_BASE_URL}{COOP_SEARCH_PATH}?api-version={COOP_API_VERSION}&direct=false"

    def validate_coop_key(self) -> None:
        if not self.coop_subscription_key:
            raise RuntimeError("COOP_SUBSCRIPTION_KEY is not set")
