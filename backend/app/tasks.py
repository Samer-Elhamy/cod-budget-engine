from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from backend.app.celery_app import celery_app
from backend.app.core.audit import write_audit
from backend.app.core.db import engine, set_system_context, set_tenant_context
from backend.app.core.encryption import decrypt_credentials
from backend.app.models import ConnectorConfig, Store, StoreDataSnapshot, StoreStateCache
from backend.app.services.plans import generate_plan
from backend.app.services.reports import monthly_report
from connectors.registry import get_adapter, merge_bundles


@celery_app.task(name="weekly_plan_all_stores")
def weekly_plan_all_stores() -> dict:
    created = 0
    with Session(engine) as session:
        set_system_context(session)
        stores = session.exec(select(Store)).all()
        for store in stores:
            set_tenant_context(session, str(store.tenant_id))
            generate_plan(session, store, week=None, user_id=None)
            created += 1
    return {"plans": created}


@celery_app.task(
    name="sync_connector",
    autoretry_for=(OSError, TimeoutError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def sync_connector_task(store_id: str, connector_name: str) -> dict:
    with Session(engine) as session:
        set_system_context(session)
        sid = uuid.UUID(store_id)
        store = session.get(Store, sid)
        if not store:
            return {"ok": False, "error": "store_not_found"}
        set_tenant_context(session, str(store.tenant_id))
        cfg = session.exec(
            select(ConnectorConfig).where(
                ConnectorConfig.tenant_id == store.tenant_id,
                ConnectorConfig.store_id == sid,
                ConnectorConfig.name == connector_name,
            )
        ).first()
        if not cfg:
            return {"ok": False, "error": "connector_not_configured"}

        try:
            credentials = decrypt_credentials(cfg.credentials_encrypted)
            bundle = get_adapter(connector_name).fetch(credentials)
            snapshot = session.exec(
                select(StoreDataSnapshot).where(
                    StoreDataSnapshot.tenant_id == store.tenant_id,
                    StoreDataSnapshot.store_id == sid,
                )
            ).first()
            if not snapshot:
                snapshot = StoreDataSnapshot(tenant_id=store.tenant_id, store_id=sid, payload={})
                session.add(snapshot)
            merged = dict(snapshot.payload or {})
            merge_bundles(merged, bundle.as_dict())
            snapshot.payload = merged
            snapshot.updated_at = datetime.now(UTC)
            cfg.last_sync_at = datetime.now(UTC)
            cache = session.get(StoreStateCache, sid)
            if cache:
                session.delete(cache)
            session.add(cfg)
            write_audit(
                session, tenant_id=store.tenant_id, store_id=store.id,
                action="connector.sync", resource_type="connector",
                resource_id=connector_name,
                details={
                    "ok": True,
                    "orders": len(bundle.orders),
                    "shipments": len(bundle.shipments),
                    "ad_spend": len(bundle.ad_spend),
                    "inventory": len(bundle.inventory),
                    "products": len(bundle.products),
                },
            )
            session.commit()
            return {
                "ok": True,
                "rows": len(bundle.orders) + len(bundle.shipments) + len(bundle.ad_spend)
                + len(bundle.inventory) + len(bundle.products),
            }
        except Exception as exc:
            session.rollback()
            write_audit(
                session, tenant_id=store.tenant_id, store_id=store.id,
                action="connector.sync_failed", resource_type="connector",
                resource_id=connector_name,
                details={"error_type": type(exc).__name__},
            )
            session.commit()
            raise


@celery_app.task(name="monthly_report_task")
def monthly_report_task(store_id: str, month: str, fmt: str = "pdf") -> dict:
    with Session(engine) as session:
        set_system_context(session)
        sid = uuid.UUID(store_id)
        store = session.get(Store, sid)
        if not store:
            return {"ok": False, "error": "store_not_found"}
        set_tenant_context(session, str(store.tenant_id))
        data, _, filename = monthly_report(session, store, month, fmt)
        return {"ok": True, "bytes": len(data), "filename": filename}
