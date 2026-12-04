"""Entry point: build the Starlette app with the MCP server, health route,
and optional API-key middleware."""

from __future__ import annotations

import logging
from typing import Any

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.requests import Request
from starlette.routing import Route
from contextlib import asynccontextmanager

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


async def health(request: Request) -> Any:
    return JSONResponse({"status": "ok"})


def build_app() -> Starlette:
    """Build the Starlette app: MCP streamable HTTP at /mcp plus /healthz."""
    cfg = load_config()

    # Get the MCP streamable HTTP app - this includes the session manager lifespan
    mcp_app = mcp.streamable_http_app(
        streamable_http_path=cfg.api_path,
        custom_starlette_routes=[],
    )

    # Add health endpoint as a custom route
    health_route = Route("/healthz", health, methods=["GET"])

    # Get routes from the MCP app
    mcp_routes = list(mcp_app.routes)

    # Create new Starlette app with additional health route
    # Note: We need to preserve the lifespan from mcp_app
    app = Starlette(
        routes=[health_route] + mcp_routes,
        lifespan=mcp_app.lifespan,  # Preserve the MCP session manager lifespan
    )

    if cfg.mcp_api_key:
        from starlette.middleware import Middleware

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