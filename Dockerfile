# Madplan API
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN uv pip install --system --no-cache .
ENV MADPLAN_DATA_DIR=/data MADPLAN_HOST=0.0.0.0 MADPLAN_PORT=8000
VOLUME ["/data"]
EXPOSE 8000
CMD ["madplan", "serve"]
