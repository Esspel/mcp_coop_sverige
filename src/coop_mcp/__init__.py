"""Coop Recept MCP server package."""
from .config import Config, load_config
from .coop_api import CoopAsyncClient, CoopAPIError
from .mcp_server import mcp, create_server
from .service import scale_recipe, set_client, get_client
__version__ = "0.1.0"
__all__ = [
    "Config",
    "load_config",
    "CoopAsyncClient",
    "CoopAPIError",
    "mcp",
    "create_server",
    "set_client",
    "get_client",
    "scale_recipe",
]