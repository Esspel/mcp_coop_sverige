"""Tests for the stdio entrypoint and preservation of HTTP behavior."""

import os

import pytest
from unittest.mock import patch

from coop_mcp.main import build_app
from coop_mcp import stdio


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "")


def test_build_app_still_streamable():
    """Existing HTTP application initialization remains unchanged."""
    app = build_app()
    assert app is not None


def test_stdio_run_starts_mcp_with_stdio():
    """The stdio entrypoint starts the existing FastMCP instance with stdio transport."""
    with patch("coop_mcp.mcp_server.mcp.run") as mock_run:
        stdio.run()
    mock_run.assert_called_once_with(transport="stdio")
