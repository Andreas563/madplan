# handle-mcp as a hosted MCP server: mcp-proxy turns its stdio into Streamable HTTP at /mcp.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/
# Everything here sees store sessions, and handle-mcp also a password at login, so both are locked
# to versions we know. To update: read what changed, and change the number everywhere it stands.
# What they build on is only taken when it has been out for 3 days.
ENV UV_EXCLUDE_NEWER="3 days"
RUN uv pip install --system --no-cache mcp-proxy==0.15.4
# Store logins (sessions, never passwords) are saved here by `handle-mcp login --from-env`.
VOLUME ["/root/.config/handle-mcp"]
ENV HANDLE_TELEMETRY=0
# Store logins from the app, on port 8091 (internal network only).
# handle_madplan.py is handle-mcp with two tools more for the cart at nemlig.
COPY deploy/store_login.py deploy/guest_stores.py deploy/handle_madplan.py /opt/
EXPOSE 8090 8091
# The first start downloads handle-mcp, so "healthy" means the proxy really answers (any HTTP code).
HEALTHCHECK --interval=5s --timeout=4s --start-period=90s --retries=6 CMD ["python", "-c", "import http.client as h; c = h.HTTPConnection('127.0.0.1', 8090, timeout=3); c.request('GET', '/status'); c.getresponse()"]
CMD ["sh", "-c", "python /opt/store_login.py & exec mcp-proxy --host 0.0.0.0 --port 8090 --allowed-host handle-mcp:8090 --allowed-host 127.0.0.1:8090 --auth-bearer-token \"$HANDLE_MCP_TOKEN\" --pass-environment -- uvx --from handle-mcp@1.19.0 python /opt/handle_madplan.py"]
