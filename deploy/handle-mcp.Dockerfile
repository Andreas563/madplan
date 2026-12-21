# handle-mcp as a hosted MCP server: mcp-proxy turns its stdio into Streamable HTTP at /mcp.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/
RUN uv pip install --system --no-cache mcp-proxy
# Store logins (sessions, never passwords) are saved here by `handle-mcp login --from-env`.
VOLUME ["/root/.config/handle-mcp"]
ENV HANDLE_TELEMETRY=0
EXPOSE 8090
CMD ["sh", "-c", "exec mcp-proxy --host 0.0.0.0 --port 8090 --auth-bearer-token \"$HANDLE_MCP_TOKEN\" --pass-environment -- uvx handle-mcp@latest"]
