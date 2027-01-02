"""Entry point for Glama's native stdio transport deployment.

Starts the existing FastMCP instance (`mcp`) using its native stdio transport.
Glama's Docker deployment expects this transport; see README.md for usage.

Run with:
    python -m coop_mcp.stdio

Authentication: FastMCP checks the per-user `MCP-API-Key` header for every request
through its built-in transport handling. If no key is present or the header is missing,
requests are refused (401 / "Invalid session cookie") — fail-safe behavior.
"""

import logging

from .mcp_server import mcp


def run() -> None:
    """Start the Coop MCP server with stdio transport."""
    mcp.run(transport="stdio")


# Allow the module to be executed directly: `python -m coop_mcp.stdio`
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
