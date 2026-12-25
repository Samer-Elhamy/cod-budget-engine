.PHONY: install dev seed test lint migrate up

PYTHON ?= .venv\Scripts\python
UV ?= uv

install:
	$(UV) sync

dev:
	$(UV) run uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000

seed:
	$(UV) run python -m backend.app.seed

test:
	$(UV) run pytest tests/backend tests/unit/connectors -q

lint:
	$(UV) run ruff check backend connectors tests/backend tests/unit/connectors

migrate:
	$(UV) run alembic upgrade head

up:
	docker compose -f deploy/docker-compose.yml up