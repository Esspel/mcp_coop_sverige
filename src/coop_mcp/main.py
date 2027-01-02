"""Entry point: build the Starlette app with the MCP server,
per-user auth middleware, and registration web routes."""

from __future__ import annotations

import logging
import secrets
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route
from starlette.staticfiles import StaticFiles

from .auth import (
    create_new_api_key,
    list_users,
    remove_user,
    revoke_user_api_key,
)
from .config import ADMIN_CODE, load_config
from .mcp_server import mcp
from .oauth_server import oauth_routes
from .web import (
    admin_page,
    landing_page,
    register_page,
    register_submit,
    revoke_key_page,
    revoke_key_submit,
    update_cookie_page,
    update_cookie_submit,
)

logger = logging.getLogger("coop_mcp")

# Hidden admin code (set in build_app from ADMIN_CODE env or auto-generated).
admin_code: str | None = None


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

    # Hidden admin code: use ADMIN_CODE env var, or generate a random one and
    # log it so it can be retrieved from docker logs.
    global admin_code
    admin_code = ADMIN_CODE or secrets.token_urlsafe(16)
    if not ADMIN_CODE:
        print(f"ADMIN_CODE not set — generated hidden admin code: {admin_code}", flush=True)
    else:
        print("ADMIN_CODE set from environment — hidden admin page enabled", flush=True)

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

    # API key revocation (GET form + POST action).
    app.routes.append(Route("/revoke-key", revoke_key_page, methods=["GET"]))
    app.routes.append(Route("/revoke-key", revoke_key_submit, methods=["POST"]))

    # Hidden admin page (easter egg: click top-right corner 5 times, then enter
    # the admin code from docker logs). Exempt from MCP auth middleware.
    app.routes.append(Route("/admin", admin_page, methods=["GET"]))

    async def admin_list_users(request: Request) -> JSONResponse:
        if not _verify_admin_code(request):
            return JSONResponse(status_code=401, content={"error": "Unauthorized"})
        return JSONResponse(list_users())

    async def admin_revoke_key(request: Request) -> JSONResponse:
        if not _verify_admin_code(request):
            return JSONResponse(status_code=401, content={"error": "Unauthorized"})
        user_id = request.path_params["user_id"]
        ok = revoke_user_api_key(user_id)
        if not ok:
            return JSONResponse(status_code=404, content={"error": "User not found"})
        return JSONResponse({"ok": True})

    async def admin_remove_user(request: Request) -> JSONResponse:
        if not _verify_admin_code(request):
            return JSONResponse(status_code=401, content={"error": "Unauthorized"})
        user_id = request.path_params["user_id"]
        ok = remove_user(user_id)
        if not ok:
            return JSONResponse(status_code=404, content={"error": "User not found"})
        return JSONResponse({"ok": True})

    async def admin_create_key(request: Request) -> JSONResponse:
        if not _verify_admin_code(request):
            return JSONResponse(status_code=401, content={"error": "Unauthorized"})
        user_id = request.path_params["user_id"]
        new_key = create_new_api_key(user_id)
        if new_key is None:
            return JSONResponse(status_code=404, content={"error": "User not found"})
        return JSONResponse({"api_key": new_key})

    app.routes.append(Route("/admin/api/users", admin_list_users, methods=["GET"]))
    app.routes.append(Route("/admin/api/revoke-key/{user_id}", admin_revoke_key, methods=["POST"]))
    app.routes.append(Route("/admin/api/remove-user/{user_id}", admin_remove_user, methods=["POST"]))
    app.routes.append(Route("/admin/api/create-key/{user_id}", admin_create_key, methods=["POST"]))

    async def admin_verify(request: Request) -> JSONResponse:
        body = await request.json()
        code = body.get("code", "")
        if secrets.compare_digest(code, admin_code):
            return JSONResponse({"ok": True})
        return JSONResponse(status_code=401, content={"error": "Invalid code"})

    app.routes.append(Route("/admin/verify", admin_verify, methods=["POST"]))

    # OAuth 2.0 Authorization Server routes (RFC 6749, RFC 7636, RFC 8414,
    # OpenID Connect Discovery). These are exempt from the auth middleware
    # which only protects the MCP path (cfg.api_path).
    for route in oauth_routes:
        app.routes.append(route)

    # OAuth 2.0 Protected Resource Metadata discovery (RFC 9728).
    # Points clients to the built-in OAuth authorization server so they can
    # discover the authorization endpoints and authenticate via Bearer token
    # (or fall back to the MCP-API-Key header).
    app.routes.append(
        Route(
            "/.well-known/oauth-protected-resource",
            oauth_protected_resource,
            methods=["GET"],
        )
    )

    # Mount static files for assets (JS, CSS, images)
    ui_dist_dir = Path(__file__).parent / "ui" / "dist"
    if ui_dist_dir.exists():
        app.mount("/ui", StaticFiles(directory=ui_dist_dir), name="ui")
        logger.info(f"Mounted UI static files from {ui_dist_dir}")
    else:
        logger.warning(f"UI dist directory not found at {ui_dist_dir}. Run 'npm run build' in src/coop_mcp/ui")

    # Serve the storeflow CDS stylesheets (linked from the web onboarding
    # templates). styles.css imports ./cds-tokens.css, which resolves to
    # /cds-tokens.css when styles.css is served at /theme.css.
    theme_css_path = Path(__file__).parent / "ui" / "src" / "styles.css"
    tokens_css_path = Path(__file__).parent / "ui" / "src" / "cds-tokens.css"
    font_path = Path(__file__).parent / "ui" / "assets" / "CoopSansVariableVF.woff2"

    async def theme_css(request: Request) -> FileResponse:
        return FileResponse(theme_css_path)

    async def tokens_css(request: Request) -> FileResponse:
        return FileResponse(tokens_css_path)

    async def coop_font(request: Request) -> FileResponse:
        return FileResponse(font_path)

    if theme_css_path.exists():
        app.routes.append(Route("/theme.css", theme_css, methods=["GET"]))
    if tokens_css_path.exists():
        app.routes.append(Route("/cds-tokens.css", tokens_css, methods=["GET"]))
    if font_path.exists():
        app.routes.append(Route("/assets/CoopSansVariableVF.woff2", coop_font, methods=["GET"]))

    # Tailwind CSS entrypoints referenced by the built UI. Serve them with the
    # correct stylesheet MIME type so browsers don't reject them as text/plain
    # (404 fallback). Content is empty — the UI's own theme.css provides the
    # actual styles — but the correct content type prevents the strict-MIME
    # stylesheet rejection error.
    async def tw_animate_css(request: Request) -> Response:
        return Response(content="", media_type="text/css")

    async def tailwind_css(request: Request) -> Response:
        return Response(content="", media_type="text/css")

    app.routes.append(Route("/tw-animate-css", tw_animate_css, methods=["GET"]))
    app.routes.append(Route("/tailwindcss", tailwind_css, methods=["GET"]))

    # Favicon: browsers request /favicon.ico on every page load. Return 204
    # to silence 404 noise in logs and console.
    async def favicon(request: Request) -> Response:
        return Response(status_code=204)

    app.routes.append(Route("/favicon.ico", favicon, methods=["GET"]))

    return app


async def oauth_protected_resource(request: Request) -> JSONResponse:
    """OAuth 2.0 Protected Resource Metadata (RFC 9728) discovery.

    Returns metadata describing how to authenticate to this resource server.
    The built-in OAuth authorization server is at the same origin, so
    ``authorization_servers`` lists the issuer URL. Clients can authenticate
    with the per-user MCP-API-Key header or with an OAuth Bearer token
    issued by the authorization server (/oauth/token).
    """
    issuer = f"{request.url.scheme}://{request.url.netloc}"
    cfg = load_config()
    return JSONResponse(
        {
            "resource": f"{issuer}{cfg.api_path}",
            "authorization_servers": [issuer],
        }
    )


def _verify_admin_code(request: Request) -> bool:
    """Verify the admin code from the X-Admin-Code header."""
    given = request.headers.get("X-Admin-Code", "")
    if admin_code is None:
        return False
    return secrets.compare_digest(given, admin_code)


app = build_app()


def run() -> None:
    import uvicorn

    cfg = load_config()
    uvicorn.run(app, host=cfg.http_host, port=cfg.http_port)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
