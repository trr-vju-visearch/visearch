FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    VISEARCH_DATA_DIR=/app/data \
    VISEARCH_DB_FILENAME=visearch.db \
    VISEARCH_UPLOADS_DIR=/app/storage/uploads \
    VISEARCH_INDEX_DIR=/app/storage/index \
    VISEARCH_ENGINE_PATH=/opt/visearch-engine

COPY pyproject.toml uv.lock README.md ./
COPY src ./src

RUN uv sync --frozen --no-dev && \
    mkdir -p /app/data /app/storage/uploads /app/storage/index /opt/visearch-engine

EXPOSE 8000

CMD ["/app/.venv/bin/uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000"]
