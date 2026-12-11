"""Unified recipe viewer: exactly one ui:// resource, only search_recipes
advertises it; other recipe tools stay plain backend tools callable via
callServerTool. Image CSP lives on the resource itself."""

import pytest

from coop_mcp.mcp_server import _RECIPE_IMAGE_DOMAINS, RECIPE_VIEWER_URI, mcp
from coop_mcp.service import _https_image_url

OLD_URIS = {"ui://coop/search", "ui://coop/detail", "ui://coop/compare"}
UI_TOOLS = {"search_recipes"}
BACKEND_TOOLS = {"get_recipe", "scale_recipe", "compare_recipes", "get_recipe_ingredients"}


@pytest.mark.asyncio
async def test_single_viewer_resource_registered():
    resources = await mcp.list_resources()
    uris = [str(r.uri) for r in resources if str(r.uri).startswith("ui://")]
    assert uris == [RECIPE_VIEWER_URI]
    assert not (OLD_URIS & set(uris))


@pytest.mark.asyncio
async def test_only_search_recipes_advertises_viewer():
    tools = {t.name: t for t in await mcp.list_tools()}
    ui = (tools["search_recipes"].meta or {}).get("ui") or {}
    assert ui.get("resourceUri") == RECIPE_VIEWER_URI
    assert set(ui.get("visibility") or []) == {"model", "app"}
    for name in BACKEND_TOOLS:
        ui = (tools[name].meta or {}).get("ui") or {}
        assert "resourceUri" not in ui, name


@pytest.mark.asyncio
async def test_viewer_resource_carries_image_csp_without_wildcard():
    result = await mcp.read_resource(RECIPE_VIEWER_URI)
    content = result.contents[0]
    assert "<html" in content.content.lower()
    assert "UI not built" not in content.content
    meta = content.meta or {}
    csp = (meta.get("ui") or {}).get("csp") or {}
    domains = csp.get("resourceDomains") or []
    assert domains == _RECIPE_IMAGE_DOMAINS
    assert "*" not in domains
    # https origins for images + data: for the inlined Coop Sans font
    assert all(d.startswith("https://") or d == "data:" for d in domains)
    assert "data:" in domains


def test_https_image_url_normalization():
    assert _https_image_url("http://res.cloudinary.com/coopsverige/image/upload/v1/x.jpg") == "https://res.cloudinary.com/coopsverige/image/upload/v1/x.jpg"
    assert _https_image_url("https://example.com/x.jpg") == "https://example.com/x.jpg"
    assert _https_image_url("") is None
    assert _https_image_url(None) is None
    assert _https_image_url(123) is None
