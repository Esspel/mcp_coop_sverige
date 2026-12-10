"""The bundled SKILL.md must be readable by MCP clients (resource + prompt)."""

import pytest

from coop_mcp.mcp_server import SKILL_URI, _read_skill, mcp


def test_skill_file_is_bundled_and_nonempty():
    text = _read_skill()
    assert "search_recipes" in text
    assert "Client-side filtering" in text
    assert "Maintenance and Continuous Evolution" in text


@pytest.mark.asyncio
async def test_skill_resource_lists_and_reads():
    resources = await mcp.list_resources()
    uris = {str(r.uri) for r in resources}
    assert SKILL_URI in uris

    result = await mcp.read_resource(SKILL_URI)
    content = result.contents[0].content  # type: ignore[attr-defined]
    assert "search_recipes" in content


@pytest.mark.asyncio
async def test_skill_prompt_lists_and_renders():
    prompts = await mcp.list_prompts()
    names = {p.name for p in prompts}
    assert "coop_skill" in names

    prompt = await mcp.get_prompt("coop_skill")
    result = await prompt.render()  # type: ignore[attr-defined]
    assert result.messages
    text = result.messages[0].content.text  # type: ignore[union-attr]
    assert "search_recipes" in text
