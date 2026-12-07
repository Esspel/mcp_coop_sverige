"""Entry point: build the Starlette app with the MCP server,
and optional API-key middleware."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import aiohttp
from starlette.applications import Starlette
from starlette.staticfiles import StaticFiles

from . import service
from .config import Config, load_config
from .coop_api import CoopAsyncClient
from .mcp_server import mcp

logger = logging.getLogger("coop_mcp")


async def _create_client(cfg: Config) -> CoopAsyncClient | None:
    """Create and configure a CoopAsyncClient from env settings."""
    session = aiohttp.ClientSession()
    client = CoopAsyncClient(
        api_key=cfg.coop_subscription_key,
        session=session,
    )
    return client


def setup_service() -> None:
    """Initialize the global CoopAsyncClient for use by service layer."""
    cfg = load_config()
    if cfg.coop_subscription_key:
        try:
            client = asyncio.run(_create_client(cfg))
            service.set_client(client)
        except Exception as exc:  # pragma: no cover - startup safety net
            logger.warning("Failed to create CoopAsyncClient: %s", exc)


def build_app() -> Starlette:
    """Build the Starlette app: MCP streamable HTTP at /mcp.

    The health endpoint is registered via @mcp.custom_route in mcp_server.py.
    """
    cfg = load_config()

    # FastMCP's http_app creates a Starlette app with the MCP endpoint
    # DNS rebinding protection must be disabled: it is a LAN service reached
    # through Docker port mapping (host:8001 -> 0.0.0.0:8000), so the Host
    # header is the docker host's LAN IP. The SDK's default allowlist only
    # permits 127.0.0.1/localhost and would reject every request with 421.
    app = mcp.http_app(transport="streamable-http")

    # Mount static files for assets (JS, CSS, images)
    ui_dist_dir = Path(__file__).parent / "ui" / "dist"
    if ui_dist_dir.exists():
        app.mount("/ui", StaticFiles(directory=ui_dist_dir), name="ui")
        logger.info(f"Mounted UI static files from {ui_dist_dir}")
    else:
        logger.warning(
            f"UI dist directory not found at {ui_dist_dir}."
            f" Run 'npm run build' in src/coop_mcp/ui"
        )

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
