from __future__ import annotations

from celery import Celery

from backend.app.core.config import settings

celery_app = Celery("cod_budget_engine", broker=settings.CELERY_BROKER_URL, backend=settings.CELERY_RESULT_BACKEND)
celery_app.conf.task_always_eager = settings.CELERY_TASK_ALWAYS_EAGER
celery_app.conf.task_eager_propagates = True