FROM python:3.12-slim

# Install uv for reproducible installs
RUN pip install --no-cache-dir uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Copy manifests first for layer caching
COPY pyproject.toml uv.lock ./
COPY src ./src

# Install the exact locked dependency set (matches local uv-managed env:
# mcp 2.3.0, starlette 1.10.0, uvicorn 0.55.0). --frozen refuses to drift
# from uv.lock; --no-dev skips pytest/ruff/etc.
RUN uv sync --frozen --no-dev

RUN useradd -m -u 1000 appuser
USER appuser

EXPOSE 8000

# uv sync created /app/.venv with the project installed; use its uvicorn
CMD [".venv/bin/uvicorn", "coop_mcp.main:app", "--host", "0.0.0.0", "--port", "8000"]
