"""Celery application entrypoint used by worker and beat containers."""

from backend.app.celery_app import celery_app
from backend.app import tasks as _tasks  # noqa: F401 — register task definitions

__all__ = ["celery_app"]
