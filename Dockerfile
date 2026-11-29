# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Build stage: resolve dependencies into a self-contained virtualenv.
# ---------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:0.8.3 /uv /uvx /bin/

# Copy packages instead of symlinking into the uv cache so the venv can be
# copied into the runtime stage without dragging the cache along.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Dependencies are cached independently of the application source.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# ---------------------------------------------------------------------------
# Runtime stage: WeasyPrint's native dependencies plus the application.
# ---------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime

# WeasyPrint loads Pango/HarfBuzz/GObject through cffi at import time.
# Fonts are installed explicitly so PDF output does not depend on the host.
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libharfbuzz-subset0 \
        libjpeg62-turbo \
        libopenjp2-7 \
        libffi8 \
        fonts-liberation \
        fonts-dejavu-core \
        openssl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY . .

RUN mkdir -p /app/data \
    && chmod +x /app/scripts/docker-entrypoint.sh

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SQLITE_DB_PATH=/app/data/resumer.db

EXPOSE 8080

# Northflank mounts the persistent volume here. The directory in the image is
# only a fallback for local `docker run` without a volume.
VOLUME ["/app/data"]

ENTRYPOINT ["/app/scripts/docker-entrypoint.sh"]
