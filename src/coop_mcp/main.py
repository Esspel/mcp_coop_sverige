"""Entry point: build the Starlette app with the MCP server,
and optional API-key middleware."""

from __future__ import annotations

import contextlib
import inspect
import logging
from typing import Any

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
from starlette.routing import Route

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


async def health(request: Any) -> Any:
    """Health check endpoint for the MCP server."""
    return JSONResponse({"status": "ok"})


def build_app():
    """Build the Starlette app: MCP streamable HTTP at /mcp.

    This creates the app and session_manager with a custom lifespan handler
    that keeps the session manager alive during request processing.

    The issue being fixed: Starlette's lifespan pattern exits after startup,
    which causes the MCP SDK's session manager to set _task_group = None,
    breaking request handling. We create a custom lifespan that keeps the
    session manager initialized across the entire server lifetime.
    """
    cfg = load_config()

    # Health route
    health_route = Route("/healthz", health, methods=["GET"])

    # Get the MCP app first to access its internal session_manager
    mcp_app = mcp.streamable_http_app(
        streamable_http_path=cfg.api_path,
    )

    # Extract the session_manager from the lambda closure
    # The lifespan in streamable_http_app is: lambda app: session_manager.run()
    # We need to access session_manager to create our own lifespan handler
    session_manager = None

    if hasattr(mcp_app, '_lifespan_context') and mcp_app._lifespan_context is not None:
        # The lifespan context is managed by Starlette's internal Lifespan class
        # The lambda function is stored internally, and session_manager is in its closure
        ls = mcp_app._lifespan_context
        # Access the lifespan function - the actual lambda
        if hasattr(ls, 'lifespan_function'):
            lifespan_func = ls.lifespan_function
        elif hasattr(ls, '_func'):
            lifespan_func = ls._func
        else:
            lifespan_func = ls

        if lifespan_func is not None:
            # Inspect the closure to find session_manager
            closure_vars = inspect.getclosurevars(lifespan_func)
            for name, value in closure_vars.nonlocals.items():
                # We're looking for the session_manager which has _task_group and _run_lock
                if hasattr(value, '_task_group') or hasattr(value, '_run_lock'):
                    session_manager = value
                    break

    # Create a custom lifespan handler that keeps the session manager alive
    # The key is to NOT let the lifespan exit after startup, which would
    # trigger the finally block in run() that sets _task_group = None
    if session_manager is not None:
        @contextlib.asynccontextmanager
        async def custom_lifespan(app: Any):
            """Custom lifespan that starts the session manager and keeps it running."""
            # Initialize the session manager state
            async with session_manager._run_lock:
                if not session_manager._has_started:
                    session_manager._has_started = True

            # We need to enter the low-level app's lifespan and create a task group
            # This mirrors what run() does, but we keep the task group alive
            import anyio

            async with session_manager.app.lifespan(session_manager.app) as lifespan_state:
                session_manager._lifespan_state = lifespan_state

                async with anyio.create_task_group() as tg:
                    session_manager._task_group = tg
                    try:
                        yield
                    finally:
                        # Cancel all tasks on shutdown
                        tg.cancel_scope.cancel()
                        session_manager._task_group = None
                        session_manager._has_started = False
    else:
        @contextlib.asynccontextmanager
        async def custom_lifespan(app: Any):
            """Fallback lifespan without session manager."""
            yield

    # Create the new Starlette app with custom lifespan and health route
    new_app = Starlette(
        routes=[health_route] + list(mcp_app.routes),
        lifespan=custom_lifespan,
    )

    if cfg.mcp_api_key:
        from .security import require_api_key

        new_app.add_middleware(Middleware(require_api_key(cfg.mcp_api_key)))

    return new_app


# Build the app at module load time for uvicorn to import
app = build_app()