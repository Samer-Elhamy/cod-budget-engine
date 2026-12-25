from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from backend.app.core.config import settings

celery_app = Celery("cod_budget_engine", broker=settings.CELERY_BROKER_URL, backend=settings.CELERY_RESULT_BACKEND)
celery_app.conf.task_always_eager = settings.CELERY_TASK_ALWAYS_EAGER
celery_app.conf.task_eager_propagates = True
celery_app.conf.include = ["backend.app.tasks"]
celery_app.conf.beat_schedule = {
    "weekly-plan-all-stores": {
        "task": "weekly_plan_all_stores",
        "schedule": crontab(minute=0, hour=6, day_of_week=1),
    },
}