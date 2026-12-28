FROM python:3.12-slim AS builder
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
RUN uv sync --no-dev

# Build UI assets
WORKDIR /app/src/coop_mcp/ui
RUN npm ci && npm run build
WORKDIR /app

FROM python:3.12-slim AS runtime
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src/coop_mcp /app/src/coop_mcp
COPY --from=builder /app/pyproject.toml /app/pyproject.toml
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

RUN useradd -m -u 1000 appuser \
    && mkdir -p /data \
    && chown -R appuser:appuser /data
USER appuser

EXPOSE 8000

# --proxy-headers + forwarded-allow-ips=* let uvicorn detect HTTPS when nginx/
# Cloudflare terminates TLS and forwards X-Forwarded-Proto. Only safe when the
# container is NOT directly reachable on a published port (see compose.yaml:
# keep 8001 internal, or bind the MCP port to the docker network only).

CMD [".venv/bin/uvicorn", "coop_mcp.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]