FROM python:3.12.16-slim-bookworm AS base
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PATH=/app/.venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM base AS test
RUN uv sync --frozen
COPY tests ./tests
CMD ["pytest"]

FROM python:3.12.16-slim-bookworm AS app
RUN useradd --system --uid 10001 plumbline && install -d -o plumbline /reports
WORKDIR /app
COPY --from=base /app/.venv /app/.venv
COPY deploy /deploy
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER plumbline
CMD ["uvicorn", "plumbline.web.app:app", "--host", "0.0.0.0", "--port", "8000"]
