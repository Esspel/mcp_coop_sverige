"""Entry point: build the Starlette app with the MCP server,
and optional API-key middleware."""

from __future__ import annotations

import logging
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.staticfiles import StaticFiles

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


def build_app() -> Starlette:
    """Build the Starlette app: MCP streamable HTTP at /mcp.

    The health endpoint is registered via @mcp.custom_route in mcp_server.py.
    """
    from starlette.applications import Starlette
    cfg = load_config()

    # FastMCP's http_app creates a Starlette app with the MCP endpoint
    # DNS rebinding protection must be disabled: it is a LAN service reached
    # through Docker port mapping (host:8001 -> 0.0.0.0:8000), so the Host
    # header is the docker host's LAN IP. The SDK's default allowlist only
    # permits 127.0.0.1/localhost and would reject every request with 421.
    # (Request-size limits from the transport layer still apply.)
    app = mcp.http_app(
        path=cfg.api_path,
        transport="streamable-http",
        host_origin_protection=False,
    )

    if cfg.mcp_api_key:
        from .security import require_api_key

        app.add_middleware(require_api_key(cfg.mcp_api_key))

    # Mount UI static files if built
    ui_dist_dir = Path(__file__).parent / "ui" / "dist"
    if ui_dist_dir.exists():
        app.mount("/ui", StaticFiles(directory=ui_dist_dir, html=True), name="ui")
        logger.info(f"Mounted UI static files from {ui_dist_dir}")
    else:
        logger.warning(f"UI dist directory not found at {ui_dist_dir}. Run 'npm run build' in src/coop_mcp/ui")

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