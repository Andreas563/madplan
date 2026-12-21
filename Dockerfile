# Madplan API. Everything runs in Docker, also the tests: `docker compose run --rm test`
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy PATH=/app/.venv/bin:$PATH
COPY pyproject.toml uv.lock README.md ./
COPY src ./src

FROM base AS test
RUN uv sync --frozen --no-cache
COPY tests ./tests
COPY deploy/store_login.py deploy/guest_stores.py ./deploy/
CMD ["sh", "-c", "ruff check . && ruff format --check . && pytest -q -p no:cacheprovider"]

FROM base AS app
RUN uv sync --frozen --no-dev --no-cache
ENV MADPLAN_DATA_DIR=/data MADPLAN_HOST=0.0.0.0 MADPLAN_PORT=8000
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s --start-period=20s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
CMD ["madplan", "serve"]
