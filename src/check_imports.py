import sys

sys.path.insert(0, "src")

try:
    from coop_mcp import main
    print("main import OK")
except Exception as exc:
    print("main import FAILED:", exc)
    import traceback

    traceback.print_exc()

try:
    from coop_mcp import scaling, jsonld_parser, coop_api, service
    print("modules import OK")
except Exception as exc:
    print("modules import FAILED:", exc)
    import traceback

    traceback.print_exc()
