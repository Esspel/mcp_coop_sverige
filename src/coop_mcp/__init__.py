"""Coop Recept MCP server package."""

__version__ = "0.1.3"

from coop_api.exceptions import CoopAPIError

from .config import Config, load_config
from .coop_api import CoopAsyncClient
from .mcp_server import create_server, mcp
from .service import get_client, scale_recipe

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
