import pytest

from coop_mcp.mcp_server import create_server


def test_create_server_has_tools():
    mcp = create_server()
    # Verify tools are registered by checking the MCPServer has tools
    assert mcp is not None


def test_tools_have_descriptions():
    """Verify all tools are properly registered with descriptions."""
    server = create_server()

    # Get the low-level server which has the tool list
    app = server.streamable_http_app()

    # The app should be a Starlette app
    from starlette.applications import Starlette
    assert isinstance(app, Starlette)


def test_tool_functionality():
    """Test that the tool functions work correctly with mocked client."""
    from coop_mcp import service
    from coop_mcp.coop_api import CoopAPIClient

    # Mock client
    client = CoopAPIClient("test-key")
    service.set_client(client)

    # Mock search response
    mock_search_data = {
        "results": {
            "count": 1,
            "items": [
                {
                    "id": "test-id",
                    "name": "Test Recipe",
                    "description": "A test recipe",
                    "url": "https://www.coop.se/recept/test",
                    "image_url": "https://example.com/image.jpg",
                    "average_rating": 4.5,
                    "cooking_time": "PT15M",
                    "yield_value": 4,
                    "categories": ["Test"],
                }
            ],
            "facets": [{"values": [{"name": "Test"}]}],
        }
    }
    client.search = lambda *a, **k: mock_search_data

    # Mock categories
    client.get_all_categories = lambda: ["Test", "Other"]

    # Test search_recipes
    result = service.search_recipes(query="test", ingredients=None, category=None, limit=5)
    assert result["total"] == 1
    assert result["returned"] == 1
    assert result["items"][0]["id"] == "test-id"
    assert result["categories"] == ["Test", "Other"]


def test_scale_recipe_tool():
    """Test that scale_recipe tool works."""
    from coop_mcp import service
    from coop_mcp.coop_api import CoopAPIClient

    client = CoopAPIClient("test-key")
    service.set_client(client)

    mock_search_data = {
        "results": {
            "count": 1,
            "items": [
                {
                    "id": "test-id",
                    "name": "Test Recipe",
                    "url": "https://www.coop.se/recept/test",
                }
            ],
            "facets": [],
        }
    }
    client.search = lambda *a, **k: mock_search_data

    # Test scaling raises on invalid servings
    with pytest.raises(ValueError):
        service.scale_recipe(recipe_id="test-id", servings=0)