import sys

sys.path.insert(0, ".")

from coop_mcp.mcp_server import create_server

mcp = create_server()
app = mcp.http_app(transport="streamable-http")
print(type(app))
for r in app.routes:
    print(type(r).__name__, getattr(r, "path", None), getattr(r, "methods", None))
