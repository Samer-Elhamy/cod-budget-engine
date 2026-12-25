from __future__ import annotations

import backend.app.tasks  # noqa: F401 — registers tasks on import


def test_celery_includes_tasks_and_weekly_beat() -> None:
    from backend.app.celery_app import celery_app

    assert "backend.app.tasks" in celery_app.conf.include
    schedule = celery_app.conf.beat_schedule
    assert "weekly-plan-all-stores" in schedule
    entry = schedule["weekly-plan-all-stores"]
    assert entry["task"] == "weekly_plan_all_stores"
    assert celery_app.tasks.get("weekly_plan_all_stores") is not None
    assert celery_app.tasks.get("sync_connector") is not None