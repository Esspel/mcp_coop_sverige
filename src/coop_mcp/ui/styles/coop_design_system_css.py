"""Coop Design System CSS as a Python module for MCP resource registration."""

# Read the CSS file
import os
_css_path = os.path.join(os.path.dirname(__file__), "coop-design-system.css")
with open(_css_path, "r", encoding="utf-8") as f:
    COOP_DESIGN_SYSTEM_CSS = f.read()

MIME_TYPE = "text/html+skybridge"

# Widget HTML resources
_widgets_dir = os.path.join(os.path.dirname(__file__), "..", "widgets")

def read_widget(widget_name: str) -> str:
    """Read a widget HTML file."""
    path = os.path.join(_widgets_dir, widget_name)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()

SEARCH_RESULTS_HTML = read_widget("search-results.html")
RECIPE_DETAIL_HTML = read_widget("recipe-detail.html")
RECIPE_COMPARISON_HTML = read_widget("recipe-comparison.html")

# UI Resource URIs
SEARCH_RESULTS_URI = "ui://widget/search-results"
RECIPE_DETAIL_URI = "ui://widget/recipe-detail"
RECIPE_COMPARISON_URI = "ui://widget/recipe-comparison"

# All UI resources
UI_RESOURCES = {
    SEARCH_RESULTS_URI: SEARCH_RESULTS_HTML,
    RECIPE_DETAIL_URI: RECIPE_DETAIL_HTML,
    RECIPE_COMPARISON_URI: RECIPE_COMPARISON_HTML,
}