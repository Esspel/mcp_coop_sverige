"""Entry point: build the Starlette app with the MCP server,
and optional API-key middleware."""

from __future__ import annotations

import logging
from typing import Any

from starlette.middleware import Middleware

from . import service
from .coop_api import CoopAPIClient
from .mcp_server import mcp
from .config import Config

logger = logging.getLogger("coop_mcp")


def load_config() -> Config:
    return Config.from_env()


def setup_service() -> None:
    cfg = load_config()
    if cfg.coop_subscription_key:
        service.set_client(CoopAPIClient(cfg.coop_subscription_key))


def build_app():
    """Build the Starlette app: MCP streamable HTTP at /mcp."""
    cfg = load_config()

    # Get the MCP app - the health route is already registered via @mcp.custom_route
    app = mcp.streamable_http_app(
        streamable_http_path=cfg.api_path,
    )

    if cfg.mcp_api_key:
        from .security import require_api_key

        app.add_middleware(Middleware(require_api_key(cfg.mcp_api_key)))

    return app


setup_service()
app = build_app()


def run() -> None:
    import uvicorn

    cfg = load_config()
    uvicorn.run(app, host=cfg.http_host, port=cfg.http_port)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()