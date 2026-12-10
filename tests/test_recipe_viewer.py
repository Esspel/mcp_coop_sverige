"""Unified recipe viewer: one ui:// resource, old widget URIs gone."""

import pytest

from coop_mcp.mcp_server import RECIPE_VIEWER_URI, mcp

OLD_URIS = {"ui://coop/search", "ui://coop/detail", "ui://coop/compare"}
VIEWER_TOOLS = {"search_recipes", "get_recipe", "scale_recipe", "compare_recipes"}


@pytest.mark.asyncio
async def test_single_viewer_resource_registered():
    resources = await mcp.list_resources()
    uris = {str(r.uri) for r in resources}
    assert RECIPE_VIEWER_URI in uris
    assert not (OLD_URIS & uris)


@pytest.mark.asyncio
async def test_recipe_tools_point_at_viewer_non_recipe_tools_do_not():
    tools = {t.name: t for t in await mcp.list_tools()}
    for name in VIEWER_TOOLS:
        ui = (tools[name].meta or {}).get("ui") or {}
        assert ui.get("resourceUri") == RECIPE_VIEWER_URI, name
        assert set(ui.get("visibility") or []) == {"model", "app"}, name
    for name in ("get_recipe_ingredients", "get_recipe_categories", "get_recipe_filters", "get_shopping_lists"):
        ui = (tools[name].meta or {}).get("ui") or {}
        assert "resourceUri" not in ui, name


@pytest.mark.asyncio
async def test_viewer_resource_serves_built_html():
    result = await mcp.read_resource(RECIPE_VIEWER_URI)
    content = result.contents[0].content  # type: ignore[attr-defined]
    assert "<html" in content.lower()
    assert "UI not built" not in content
