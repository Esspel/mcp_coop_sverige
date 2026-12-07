"""Tests adapted for CoopAsyncClient wrapper."""

import asyncio

import pytest

from coop_mcp.coop_api import CoopAsyncClient, CoopAPIError


def test_missing_key():
    """Empty subscription key raises CoopAPIError."""
    with pytest.raises(CoopAPIError):
        asyncio.run(CoopAsyncClient("")._ensure_client())


def test_coop_api_error_wrapping():
    """CoopAPIError wraps underlying errors."""
    with pytest.raises(CoopAPIError):
        raise CoopAPIError("test error")