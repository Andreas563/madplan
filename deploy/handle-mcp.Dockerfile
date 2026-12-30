# handle-mcp as a hosted MCP server: mcp-proxy turns its stdio into Streamable HTTP at /mcp.
# Everything here sees store sessions, and handle-mcp also a password at login. So nothing is fetched
# while it runs: both images and every package are locked, packages with hashes. How to update:
# docs/HOSTING.md.
FROM python:3.12.16-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /uvx /usr/local/bin/
# mcp-proxy and handle-mcp need different versions of the same packages, so each has its own place.
COPY deploy/mcp-proxy.lock deploy/handle-mcp.lock /tmp/
RUN uv pip install --system --no-cache --require-hashes --only-binary :all: -r /tmp/mcp-proxy.lock \
    && uv venv /opt/handle \
    && uv pip install --python /opt/handle/bin/python --no-cache --require-hashes --only-binary :all: -r /tmp/handle-mcp.lock
# Store logins (sessions, never passwords) are saved here by `handle-mcp login --from-env`.
VOLUME ["/root/.config/handle-mcp"]
ENV HANDLE_TELEMETRY=0
# Store logins from the app, on port 8091 (internal network only).
# handle_madplan.py is handle-mcp with two tools more for the cart at nemlig.
COPY deploy/store_login.py deploy/guest_stores.py deploy/handle_madplan.py /opt/
EXPOSE 8090 8091
# "Healthy" means the proxy really answers (any HTTP code).
HEALTHCHECK --interval=5s --timeout=4s --start-period=90s --retries=6 CMD ["python", "-c", "import http.client as h; c = h.HTTPConnection('127.0.0.1', 8090, timeout=3); c.request('GET', '/status'); c.getresponse()"]
CMD ["sh", "-c", "python /opt/store_login.py & exec mcp-proxy --host 0.0.0.0 --port 8090 --allowed-host handle-mcp:8090 --allowed-host 127.0.0.1:8090 --auth-bearer-token \"$HANDLE_MCP_TOKEN\" --pass-environment -- /opt/handle/bin/python /opt/handle_madplan.py"]
