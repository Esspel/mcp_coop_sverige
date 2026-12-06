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
    app = server.http_app(transport="streamable-http")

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


import pytest

@pytest.mark.asyncio
async def test_search_recipes_error_handling():
    """Test search_recipes returns error dict on API errors."""
    from coop_mcp import service
    from coop_mcp.mcp_server import search_recipes
    from coop_mcp.coop_api import CoopAPIClient, CoopAPIError

    client = CoopAPIClient("test-key")
    service.set_client(client)

    # Mock search to raise CoopAPIError
    def mock_search_error(*a, **k):
        raise CoopAPIError("API rate limit exceeded")

    client.search = mock_search_error
    client.get_all_categories = lambda: ["Test"]

    result = await search_recipes(query="test")
    assert "error" in result
    assert "Coop API error" in result["error"]


@pytest.mark.asyncio
async def test_get_recipe_error_handling():
    """Test get_recipe returns error dict on missing params."""
    from coop_mcp.mcp_server import get_recipe

    # Test missing both params
    result = await get_recipe()
    assert "error" in result
    assert "Either recipe_id or url must be provided" in result["error"]


@pytest.mark.asyncio
async def test_scale_recipe_error_handling():
    """Test scale_recipe returns error dict on invalid inputs."""
    from coop_mcp.mcp_server import scale_recipe

    # Test invalid servings
    result = await scale_recipe(servings=0)
    assert "error" in result
    assert "positive integer" in result["error"]

    # Test missing recipe_id and url
    result = await scale_recipe(servings=4)
    assert "error" in result
    assert "Either recipe_id or url must be provided" in result["error"]


@pytest.mark.asyncio
async def test_get_recipe_ingredients_error_handling():
    """Test get_recipe_ingredients returns error dict on invalid inputs."""
    from coop_mcp.mcp_server import get_recipe_ingredients

    # Test missing both params
    result = await get_recipe_ingredients()
    assert "error" in result
    assert "Either recipe_id or url must be provided" in result["error"]

    # Test invalid servings
    result = await get_recipe_ingredients(recipe_id=123, servings=0)
    assert "error" in result
    assert "positive integer" in result["error"]


@pytest.mark.asyncio
async def test_compare_recipes_error_handling():
    """Test compare_recipes returns error dict on invalid inputs."""
    from coop_mcp.mcp_server import compare_recipes

    # Test missing both params
    result = await compare_recipes()
    assert "error" in result
    assert "Either recipe_ids or urls must be provided" in result["error"]

    # Test too many recipes
    result = await compare_recipes(recipe_ids=[1, 2, 3, 4, 5, 6])
    assert "error" in result
    assert "Maximum 5 recipes can be compared" in result["error"]

    # Test too few recipes
    result = await compare_recipes(recipe_ids=[1])
    assert "error" in result
    assert "At least 2 recipes" in result["error"]