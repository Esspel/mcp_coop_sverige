import pytest

from coop_mcp import service
from coop_mcp.coop_api import CoopAPIClient
from coop_mcp.coop_api import CoopAPIError


def test_set_client_and_search():
    client = CoopAPIClient("key")
    service.set_client(client)
    data = {"results": {"count": 1, "items": [{"id": "1", "name": "A", "url": "https://external.api.coop.se/x"}], "facets": [{"values": [{"name": "Cat"}]}]}}
    client.search = lambda *a, **k: data
    client.categories = lambda: ["Cat"]
    result = service.search_recipes(None, None, None)
    assert result["total"] == 1
    assert result["returned"] == 1
    assert result["items"][0]["id"] == "1"
    assert result["categories"] == ["Cat"]


def test_get_recipe_by_id_missing():
    service.set_client(CoopAPIClient("key"))
    # Mock search to return empty results
    client = service.get_client()
    client.search = lambda *a, **k: {"results": {"count": 0, "items": [], "facets": []}}
    with pytest.raises(ValueError):
        service.get_recipe(recipe_id="nope")


def test_scale_recipe_invalid_servings():
    service.set_client(CoopAPIClient("key"))
    with pytest.raises(ValueError):
        service.scale_recipe(recipe_id="x", servings=0)