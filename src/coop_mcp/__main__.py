"""Support ``python -m coop_mcp`` (HTTP / Streamable HTTP) and
``python -m coop_mcp.stdio`` (native stdio).

- ``python -m coop_mcp`` → HTTP (Streamable HTTP) app via ``build_app()``.
- ``python -m coop_mcp.stdio`` → FastMCP instance started with stdio transport.

"""

from .main import run
from .stdio import run as stdio_run

if __name__ == "__main__":
    import logging

    logging.basicConfig(level=logging.INFO)
    run()
