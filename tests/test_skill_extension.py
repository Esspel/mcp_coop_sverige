"""SEP-2640 Skills extension: discover + retrieve the bundled SKILL.md."""

from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.skills.client import SkillsClientExtension

from coop_mcp.mcp_server import _SKILL_PATH, SKILL_SKILL_URI, mcp

MIRROR = Path(__file__).parent.parent / ".claude" / "skills" / "coop-mcp" / "SKILL.md"


def test_skill_files_stay_byte_identical():
    assert _SKILL_PATH.read_bytes() == MIRROR.read_bytes()


@pytest.mark.asyncio
async def test_skills_list_and_get_via_extension():
    async with Client(mcp, extensions=[SkillsClientExtension()]) as client:
        skills = await client.list_skills()
        assert [s.uri for s in skills] == [SKILL_SKILL_URI]
        assert skills[0].frontmatter.name == "coop-mcp"
        assert skills[0].frontmatter.description

        entry = await client.get_skill(SKILL_SKILL_URI)
        assert entry.uri == SKILL_SKILL_URI
        assert [r.uri for r in entry.resources] == [SKILL_SKILL_URI]

        skill = await client.read_skill(SKILL_SKILL_URI)
        assert skill.files["SKILL.md"] == _SKILL_PATH.read_bytes()


@pytest.mark.asyncio
async def test_skill_resource_also_readable_without_extension():
    # Fallback for clients that only do resources/read on skill:// URIs.
    async with Client(mcp) as client:
        result = await client.read_resource(SKILL_SKILL_URI)
        assert "search_recipes" in result[0].text
