# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY backend ./backend
COPY contracts ./contracts
COPY connectors ./connectors
COPY core ./core
COPY agents ./agents
COPY gateway ./gateway
COPY privacy ./privacy
COPY sim ./sim
RUN uv sync --frozen --no-dev

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY --from=builder /app /app
EXPOSE 8000
# Apply DB migrations before serving; alembic.ini lives at the repo root.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn backend.app.main:app --host 0.0.0.0 --port 8000"]
