FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# WeasyPrint needs Pango/HarfBuzz plus fonts for predictable PDF output.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz-subset0 \
    libjpeg62-turbo \
    libopenjp2-7 \
    libffi8 \
    fonts-liberation \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies before copying the source for better layer caching.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY . .

RUN mkdir -p /app/data

ENV PYTHONPATH=/app
ENV PATH="/app/.venv/bin:$PATH"
ENV SQLITE_DB_PATH=/app/data/resumer.db

EXPOSE 8000

VOLUME ["/app/data"]

# Honor the platform's PORT (Render/Fly set it); default to 8000 locally.
CMD ["sh", "-c", "uv run uvicorn api.index:app --host 0.0.0.0 --port ${PORT:-8000}"]
