"""Entry point: build the Starlette app with the MCP server, health route,
and optional API-key middleware."""

from __future__ import annotations

import logging
from typing import Any

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.requests import Request
from starlette.routing import Route

from . import service
from .coop_api import CoopAPIClient
from .mcp_server import mcp, get_app

logger = logging.getLogger("coop_mcp")


def load_config() -> Any:
    from .config import Config

    return Config.from_env()


def setup_service() -> None:
    cfg = load_config()
    if cfg.coop_subscription_key:
        service.set_client(CoopAPIClient(cfg.coop_subscription_key))


def health(request: Request) -> Any:
    return JSONResponse({"status": "ok"})


def build_app() -> Starlette:
    """Build the Starlette app: MCP streamable HTTP at /mcp plus /healthz."""
    setup_service()

    # Get the MCP app
    app = get_app()

    # Add health endpoint
    health_route = Route("/healthz", health, methods=["GET"])

    # Create new Starlette app with both routes
    new_app = Starlette(routes=[health_route] + list(app.routes))

    cfg = load_config()
    if cfg.mcp_api_key:
        from starlette.middleware import Middleware

        from .security import require_api_key

        new_app.add_middleware(Middleware(require_api_key(cfg.mcp_api_key)))

    return new_app


app = build_app()


def run() -> None:
    import uvicorn

    cfg = load_config()
    uvicorn.run(app, host=cfg.http_host, port=cfg.http_port)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()