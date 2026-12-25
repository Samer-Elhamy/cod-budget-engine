from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from backend.app.celery_app import celery_app
from backend.app.core.db import engine, tenant_context
from backend.app.core.encryption import decrypt_credentials
from backend.app.models import ConnectorConfig, Store, StoreDataSnapshot
from backend.app.services.plans import generate_plan
from backend.app.services.reports import monthly_report
from connectors.registry import get_adapter, merge_bundles


@celery_app.task(name="weekly_plan_all_stores")
def weekly_plan_all_stores() -> dict:
    created = 0
    with Session(engine) as session:
        for store in session.exec(select(Store)).all():
            tenant_context.set(str(store.tenant_id))
            generate_plan(session, store, week=None, user_id=None)
            created += 1
    return {"plans": created}


@celery_app.task(name="sync_connector")
def sync_connector_task(store_id: str, connector_name: str) -> dict:
    with Session(engine) as session:
        sid = uuid.UUID(store_id)
        store = session.get(Store, sid)
        if not store:
            return {"ok": False, "error": "store_not_found"}
        tenant_context.set(str(store.tenant_id))
        cfg = session.exec(
            select(ConnectorConfig).where(
                ConnectorConfig.store_id == sid,
                ConnectorConfig.name == connector_name,
            )
        ).first()
        if not cfg:
            return {"ok": False, "error": "connector_not_configured"}
        creds = decrypt_credentials(cfg.credentials_encrypted)
        adapter = get_adapter(connector_name)
        bundle = adapter.fetch(creds)
        snap = session.exec(
            select(StoreDataSnapshot).where(StoreDataSnapshot.store_id == sid)
        ).first()
        if not snap:
            snap = StoreDataSnapshot(tenant_id=store.tenant_id, store_id=sid, payload={})
            session.add(snap)
        merge_bundles(snap.payload, bundle.as_dict())
        snap.updated_at = datetime.now(UTC)
        cfg.last_sync_at = datetime.now(UTC)
        session.add(cfg)
        session.commit()
        return {"ok": True, "rows": len(bundle.orders) + len(bundle.shipments) + len(bundle.ad_spend)}


@celery_app.task(name="monthly_report_task")
def monthly_report_task(store_id: str, month: str, fmt: str = "pdf") -> dict:
    with Session(engine) as session:
        sid = uuid.UUID(store_id)
        store = session.get(Store, sid)
        if not store:
            return {"ok": False}
        tenant_context.set(str(store.tenant_id))
        data, _, name = monthly_report(session, store, month, fmt)
        return {"ok": True, "bytes": len(data), "filename": name}