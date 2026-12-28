# System

## Overview

`coop-mcp` is a Python package (`coop-mcp` v0.1.3) providing a Coop Recept MCP server. It exposes FastMCP tools (`search_recipes`, `get_recipe`, `scale_recipe`, `get_shopping_lists`, `get_personal_offers`, `get_stores_by_coordinates`, `get_store_info`, `get_store_offers`) over a Starlette app that also serves web onboarding routes (`/`, `/register`, `/update-cookie`) and static UI assets at `/ui`. Per-user authentication uses MCP-API-Key headers with PBKDF2-hashed keys; each user gets their own Coop client bound via contextvars.

## Stack

- Python >=3.10 (requires-python, mypy python_version 3.10, ruff target py310)
- uv (uv.lock, uv sync), setuptools build backend
- fastmcp>=4.0.0,<5 (MCP SDK mcp 2.3.0), Starlette/Uvicorn
- Libraries: beautifulsoup4, httpx, cryptography
- Tooling: ruff (line-length 220, select E,F,I,W), mypy --strict, pytest (asyncio_mode=auto)

## Constraints

The constraint files under this directory encode the project's rules, examples, and anti-patterns:

- stack/ — toolchain and dependency policy
- architecture/ — layering and module organization
- patterns/ — error handling, logging, validation, data fetching, testing
- style/ — naming and import conventions
- domain/ — domain vocabulary
- ops/ — deployment requirements and database (SQLite user accounts + audit log)
- components/ — UI static asset mounting

Each constraint file follows the format: Category, Constraint ID, Title, Description, Rationale, Severity, Layer, References, then Rules, Examples, and Anti-patterns.
