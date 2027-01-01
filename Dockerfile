# Madplan API. Everything runs in Docker, also the tests: `docker compose run --rm test`
# Both images and every package are locked, packages with hashes. How to update: docs/HOSTING.md.
FROM python:3.12.16-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS base
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy PATH=/app/.venv/bin:$PATH
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
# uv.lock does not cover what builds madplan itself, so that is locked in deploy/build.lock.
COPY deploy/build.lock /tmp/
RUN uv venv && uv pip install --no-cache --require-hashes --only-binary :all: -r /tmp/build.lock

FROM base AS test
RUN uv sync --frozen --no-build-isolation --inexact --no-cache
COPY tests ./tests
COPY deploy ./deploy
# tests/test_versions.py reads the locked version of handle-mcp in these.
COPY docker-compose.yml Dockerfile ./
COPY skills/madplan/README.md ./skills/madplan/
COPY server/madplan-login server/madplan-kode server/udgiv ./server/
CMD ["sh", "-c", "ruff check . && ruff format --check . && pytest -q -p no:cacheprovider -n 4"]

# The tests in a real browser: `docker build --target browser -t madplan-browser . && docker run --rm madplan-browser`
FROM test AS browser
ENV BROWSER_REQUIRED=1
# libatomic1: Playwright's own node cannot start without it here.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && uv sync --frozen --no-build-isolation --inexact --no-cache --group browser \
    && playwright install --with-deps --only-shell chromium
# loadfile: each file runs in one worker, in order, so the shared demo data is the same every time.
CMD ["sh", "-c", "pytest -q -p no:cacheprovider -n 4 --dist loadfile --durations=5 tests/test_browser*.py"]

FROM base AS app
RUN uv sync --frozen --no-build-isolation --inexact --no-dev --no-cache
# The container is read-only, so Python can never save what it compiles: do it once, here. Without
# this every start translates all the code again, which doubles the time the site is away.
RUN python -m compileall -q -j 0 /usr/local/lib/python3.12 /app/.venv /app/src
ENV MADPLAN_DATA_DIR=/data MADPLAN_HOST=0.0.0.0 MADPLAN_PORT=8000
VOLUME ["/data"]
EXPOSE 8000
# Asks every 2 s while starting, so "healthy" comes as soon as the app answers.
HEALTHCHECK --interval=30s --timeout=4s --start-period=120s --start-interval=2s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
CMD ["madplan", "serve"]
