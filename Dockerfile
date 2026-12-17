FROM python:3.12-slim

# uv fijado a la misma versión que en local
COPY --from=ghcr.io/astral-sh/uv:0.13.14 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

# Primero solo las dependencias (≈ copiar package.json + lockfile antes que el código,
# para que la capa se cachee mientras no cambie el lock)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app
COPY rag ./rag
COPY guardrails ./guardrails
COPY llm ./llm
COPY agents ./agents
COPY mcp_server ./mcp_server
COPY scripts/__init__.py scripts/catalog.py ./scripts/

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
