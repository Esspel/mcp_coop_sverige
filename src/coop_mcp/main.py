"""Entry point: build the Starlette app with the MCP server,
per-user auth middleware, and registration web routes."""

from __future__ import annotations

import logging
from pathlib import Path

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.staticfiles import StaticFiles

from .config import load_config
from .mcp_server import mcp
from .web import landing_page, register_page, register_submit, update_cookie_page, update_cookie_submit

logger = logging.getLogger("coop_mcp")


def build_app() -> Starlette:
    """Build the Starlette app.

    - MCP streamable HTTP at cfg.api_path, protected by per-user API-key auth.
    - /register (GET/POST) and / (GET) for account onboarding (no auth).
    - /healthz is registered via @mcp.custom_route in mcp_server.py.
    - /ui serves static widget assets (exempt from auth).
    """
    from starlette.middleware import Middleware

    from .security import require_user_auth_for_path

    cfg = load_config()

    # FastMCP's http_app creates a Starlette app with the MCP endpoint.
    # DNS rebinding protection disabled: LAN service reached through Docker
    # port mapping (host:8001 -> 0.0.0.0:8000), so Host header is the docker
    # host's LAN IP. SDK default allowlist only permits 127.0.0.1/localhost.
    middleware = [Middleware(require_user_auth_for_path(cfg.api_path))]
    app = mcp.http_app(transport="streamable-http", path=cfg.api_path, middleware=middleware)

    # Web onboarding routes (no auth required).
    app.routes.append(Route("/", landing_page, methods=["GET"]))
    app.routes.append(Route("/register", register_page, methods=["GET"]))
    app.routes.append(Route("/register", register_submit, methods=["POST"]))
    app.routes.append(Route("/update-cookie", update_cookie_page, methods=["GET"]))
    app.routes.append(Route("/update-cookie", update_cookie_submit, methods=["POST"]))

    # Mount static files for assets (JS, CSS, images)
    ui_dist_dir = Path(__file__).parent / "ui" / "dist"
    if ui_dist_dir.exists():
        app.mount("/ui", StaticFiles(directory=ui_dist_dir), name="ui")
        logger.info(f"Mounted UI static files from {ui_dist_dir}")
    else:
        logger.warning(f"UI dist directory not found at {ui_dist_dir}. Run 'npm run build' in src/coop_mcp/ui")

    return app


app = build_app()


def run() -> None:
    import uvicorn

    cfg = load_config()
    uvicorn.run(app, host=cfg.http_host, port=cfg.http_port)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
