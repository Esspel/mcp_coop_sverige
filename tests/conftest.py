import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("COOP_SUBSCRIPTION_KEY", "test-key")
    monkeypatch.setenv("MCP_API_KEY", "")
