"""Support ``python -m coop_mcp`` (documented entry point)."""

from .main import run

if __name__ == "__main__":
    import logging

    logging.basicConfig(level=logging.INFO)
    run()
