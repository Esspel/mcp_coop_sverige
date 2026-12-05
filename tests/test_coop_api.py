import pytest
import httpx

from coop_mcp.coop_api import CoopAPIClient, CoopAPIError


def make_client():
    return CoopAPIClient("test-key")


def test_missing_key():
    with pytest.raises(CoopAPIError):
        CoopAPIClient("")


def test_search_401(monkeypatch):
    client = make_client()

    class FakeResponse:
        status_code = 401
        def raise_for_status(self):
            raise httpx.HTTPStatusError("Unauthorized", request=None, response=None)
        def json(self):
            return {}

    monkeypatch.setattr(client._client._client, "post", lambda *a, **k: FakeResponse())
    with pytest.raises(CoopAPIError):
        client.search()


def test_categories_from_facets():
    client = make_client()
    data = {"results": {"facets": [{"values": [{"name": "Pannkakor"}, {"name": "Pasta"}, {"name": "Pannkakor"}]}]}}
    cats = client.extract_categories(data)
    assert cats == ["Pannkakor", "Pasta"]
