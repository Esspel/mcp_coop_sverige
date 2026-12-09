"""Coop Recept MCP server package."""

from .config import Config, load_config
from .coop_api import CoopAPIError, CoopAsyncClient
from .mcp_server import create_server, mcp
from .service import get_client, scale_recipe

__version__ = "0.1.0"
__all__ = [
    "Config",
    "load_config",
    "CoopAsyncClient",
    "CoopAPIError",
    "mcp",
    "create_server",
    "get_client",
    "scale_recipe",
]
