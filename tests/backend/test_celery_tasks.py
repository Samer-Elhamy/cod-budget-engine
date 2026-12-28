from __future__ import annotations

import uuid

from sqlmodel import Session, SQLModel, create_engine, select
from sqlmodel.pool import StaticPool

from backend.app.core.encryption import encrypt_credentials
from backend.app.models import (
    AuditLog,
    ConnectorConfig,
    Store,
    StoreDataSnapshot,
    Tenant,
)
from backend.app import tasks as task_module
from backend.app.worker import celery_app
from connectors.store_adapter import CanonicalBundle


def test_celery_worker_registers_scheduled_and_operational_tasks() -> None:
    expected = {
        "weekly_plan_all_stores",
        "sync_connector",
        "monthly_report_task",
    }
    assert expected.issubset(set(celery_app.tasks))
    assert celery_app.conf.timezone == "Africa/Cairo"
    schedule = celery_app.conf.beat_schedule["weekly-plan-all-stores-every-monday"]
    assert schedule["task"] == "weekly_plan_all_stores"


def test_connector_sync_and_monthly_report_tasks_execute_and_persist(
    monkeypatch,
) -> None:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(test_engine)
    monkeypatch.setattr(task_module, "engine", test_engine)

    with Session(test_engine) as session:
        tenant = Tenant(name="Celery tenant", slug="celery-tenant")
        session.add(tenant)
        session.flush()
        store = Store(
            tenant_id=tenant.id,
            name="Celery store",
            slug="celery-store",
            weekly_budget=1000,
        )
        session.add(store)
        session.flush()
        store_id = str(store.id)
        session.add(
            ConnectorConfig(
                tenant_id=tenant.id,
                store_id=store.id,
                name="shopify",
                credentials_encrypted=encrypt_credentials(
                    {"shop_domain": "example.myshopify.com", "access_token": "test-token"}
                ),
            )
        )
        session.commit()

    class FakeAdapter:
        def fetch(self, credentials):
            assert credentials["shop_domain"] == "example.myshopify.com"
            assert credentials["access_token"] == "test-token"
            return CanonicalBundle(
                orders=[
                    {
                        "id": "CELERY-ORDER-1",
                        "order_date": "2026-12-22",
                        "total": 250.0,
                    }
                ]
            )

    monkeypatch.setattr(task_module, "get_adapter", lambda _name: FakeAdapter())

    sync_result = task_module.sync_connector_task.run(store_id, "shopify")
    assert sync_result["ok"] is True
    assert sync_result["rows"] == 1
    assert sync_result["batch_id"]
    assert sync_result["meta"] == {}

    with Session(test_engine) as session:
        snapshot = session.exec(
            select(StoreDataSnapshot).where(StoreDataSnapshot.store_id == uuid.UUID(store_id))
        ).first()
        assert snapshot is not None
        assert snapshot.payload["orders"][0]["id"] == "CELERY-ORDER-1"

        audit = session.exec(
            select(AuditLog).where(
                AuditLog.store_id == uuid.UUID(store_id),
                AuditLog.action == "connector.sync",
            )
        ).first()
        assert audit is not None
        assert audit.details["ok"] is True

    report_result = task_module.monthly_report_task.run(store_id, "2026-12", "html")
    assert report_result["ok"] is True
    assert report_result["filename"] == "report-2026-12.html"
    assert report_result["bytes"] > 0

    planned: list[str] = []

    def fake_generate_plan(_session, store, *, week, user_id):
        planned.append(str(store.id))
        assert user_id is None

    monkeypatch.setattr(task_module, "generate_plan", fake_generate_plan)
    weekly_result = task_module.weekly_plan_all_stores.run()
    assert weekly_result == {"plans": 1}
    assert planned == [store_id]
