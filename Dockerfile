FROM python:3.12-slim

# Install uv for reproducible installs and Node.js for UI build
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    git \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# Configure uv/pip with longer timeouts and retries for unreliable networks
ENV UV_HTTP_TIMEOUT=300 \
    UV_RETRY=5 \
    PIP_TIMEOUT=300 \
    PIP_RETRIES=5

RUN pip install --no-cache-dir uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Copy manifests first for layer caching
COPY pyproject.toml uv.lock ./
COPY src ./src

# Install Python dependencies
RUN uv sync --frozen --no-dev

# Build UI assets
WORKDIR /app/src/coop_mcp/ui
RUN npm ci && npm run build
WORKDIR /app

RUN useradd -m -u 1000 appuser
USER appuser

EXPOSE 8000

# uv sync created /app/.venv with the project installed; use its uvicorn
CMD [".venv/bin/uvicorn", "coop_mcp.main:app", "--host", "0.0.0.0", "--port", "8000"]