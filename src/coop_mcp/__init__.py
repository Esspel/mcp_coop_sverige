"""Coop Recept MCP server package."""

from .config import Config
from .coop_api import CoopAPIClient
from .mcp_server import mcp
from .service import set_client, scale_recipe

__version__ = "0.1.0"
__all__ = [
    "Config",
    "CoopAPIClient",
    "mcp",
    "set_client",
    "scale_recipe",
]