"""Coop Recept MCP server package."""

from .config import Config
from .coop_api import CoopAPIClient
from .mcp_server import mcp
from .service import scale_recipe, set_client

__version__ = "0.1.0"
__all__ = [
    "Config",
    "CoopAPIClient",
    "mcp",
    "set_client",
    "scale_recipe",
]
