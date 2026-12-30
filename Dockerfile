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
COPY deploy ./deploy
# tests/test_versions.py reads the locked version of handle-mcp in these.
COPY docker-compose.yml ./
COPY server/madplan-login server/madplan-kode ./server/
CMD ["sh", "-c", "ruff check . && ruff format --check . && pytest -q -p no:cacheprovider"]

# The tests in a real browser: `docker build --target browser -t madplan-browser . && docker run --rm madplan-browser`
FROM test AS browser
ENV BROWSER_REQUIRED=1
# libatomic1: Playwright's own node cannot start without it here.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && uv sync --frozen --no-cache --group browser \
    && playwright install --with-deps --only-shell chromium
CMD ["sh", "-c", "pytest -q -p no:cacheprovider --durations=5 tests/test_browser*.py"]

FROM base AS app
RUN uv sync --frozen --no-dev --no-cache
ENV MADPLAN_DATA_DIR=/data MADPLAN_HOST=0.0.0.0 MADPLAN_PORT=8000
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s --start-period=20s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
CMD ["madplan", "serve"]
