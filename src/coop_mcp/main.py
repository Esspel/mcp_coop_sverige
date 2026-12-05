"""Entry point: build the Starlette app with the MCP server."""

from __future__ import annotations

import logging
from pathlib import Path

from starlette.middleware import Middleware
from starlette.staticfiles import StaticFiles

from mcp.server.transport_security import TransportSecuritySettings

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

    # streamable_http_app() wires up the session manager's lifespan, which
    # starts/stops the StreamableHTTP session manager around the app's life.
    #
    # DNS rebinding protection must be disabled: it is a LAN service reached
    # through Docker port mapping (host:8001 -> 0.0.0.0:8000), so the Host
    # header is the docker host's LAN IP, not localhost.
    app = mcp.streamable_http_app(
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    # Mount static files from the UI dist directory (for any assets not inlined)
    ui_dist_dir = Path(__file__).parent / "ui" / "dist"
    if ui_dist_dir.exists():
        app.mount("/ui/assets", StaticFiles(directory=ui_dist_dir / "assets"), name="ui-assets")
        logger.info("Mounted UI static files from %s", ui_dist_dir)
    else:
        logger.warning("UI dist directory not found at %s. Run 'npm run build' in src/coop_mcp/ui", ui_dist_dir)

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