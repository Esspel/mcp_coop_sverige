"""Issue regressions: instruction splitting, ingredient preparation,
theme spacing tokens, and the frontend Select onChange contract."""

import re
from pathlib import Path

from coop_mcp import service
from coop_mcp.ingredient_parser import parse_ingredients

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "src/coop_mcp/ui/src/widgets/RecipeViewer.tsx"
THEME = ROOT / "src/coop_mcp/ui/src/coop-theme.css"


def _detail(instructions):
    return service._normalize_detail_response(
        {
            "id": 1,
            "name": "Test",
            "cookingInstructions": instructions,
            "recipePart": [{"name": None, "ingredients": []}],
        }
    )


def test_instructions_split_on_br_and_newlines():
    out = _detail("Blanda allt.<br>Stek pannkakor.<br/><br/>Servera med bär.")
    assert out["instructions"] == ["Blanda allt.", "Stek pannkakor.", "Servera med bär."]


def test_instructions_numbered_text_splits_into_steps():
    out = _detail("1. Sätt ugnen på 200 grader. 2. Lägg laxen i formen. 3. Grädda 20 minuter.")
    assert out["instructions"] == [
        "Sätt ugnen på 200 grader.",
        "Lägg laxen i formen.",
        "Grädda 20 minuter.",
    ]


def test_instructions_list_with_embedded_breaks_flattens():
    detail = service._normalize_detail_response(
        {
            "id": 1,
            "name": "Test",
            "cookingInstructions": ["<p>Sätt ugnen på 200 grader.</p>\n<p>Lägg laxen i formen.</p>"],
            "recipePart": [{"name": None, "ingredients": []}],
        }
    )
    assert detail["instructions"] == ["Sätt ugnen på 200 grader.", "Lägg laxen i formen."]


def test_structured_ingredient_keeps_preparation_text():
    parsed = parse_ingredients(
        [
            {
                "name": "havregryn",
                "quantity": "3.5",
                "unit": "dl",
                "prePreparation": "sköljda",
                "postPreparation": ", vanliga eller glutenfria",
            },
            {
                "name": "smör",
                "quantity": "0.0",
                "unit": "",
                "postPreparation": "eller olja till stekning",
            },
        ]
    )
    with_qty, no_qty = parsed
    assert with_qty.preparation == "sköljda, vanliga eller glutenfria"
    assert no_qty.preparation == "eller olja till stekning"
    assert no_qty.quantity_min is None  # still no invented quantity


def test_theme_defines_every_spacing_and_radius_var_it_uses():
    css = THEME.read_text(encoding="utf-8")
    defined = set(re.findall(r"(--[\w-]+)\s*:", css))
    used = set(re.findall(r"var\((--[\w-]+)", css))
    theme_owned = {v for v in used - defined if re.match(r"--(space|radius)-\w", v)}
    assert theme_owned == set(), f"undefined theme vars: {sorted(theme_owned)}"


def test_viewer_unwraps_select_option_objects_and_searches_immediately():
    src = VIEWER.read_text(encoding="utf-8")
    # SDK Select onChange receives the selected Option object, not a string.
    selects = re.findall(r"<Select\b.*?(?=<\/label>|<label)", src, re.S)
    assert len(selects) >= 6, f"expected all filter selects, found {len(selects)}"
    for s in selects:
        assert "selectValue(" in s, f"Select does not unwrap option object:\n{s[:300]}"
    assert "enligt originalreceptet" not in src
    assert "performSearch(next)" in src or "performSearch({ ...searchParams" in src
    # meal_type is list[str] on the backend
    assert "meal_type?: string[];" in src
