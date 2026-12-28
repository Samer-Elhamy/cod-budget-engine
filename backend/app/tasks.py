from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlmodel import Session, select

from backend.app.celery_app import celery_app
from backend.app.core.audit import write_audit
from backend.app.core.db import engine, set_system_context, set_tenant_context
from backend.app.core.encryption import decrypt_credentials
from backend.app.models import (
    ConnectorConfig,
    IngestBatch,
    Store,
    StoreDataSnapshot,
    StoreStateCache,
)
from backend.app.services.plans import generate_plan
from backend.app.services.reports import monthly_report
from connectors.registry import get_adapter, merge_bundles
from connectors.validation import validate_bundle


@celery_app.task(name="weekly_plan_all_stores")
def weekly_plan_all_stores() -> dict:
    created = 0
    with Session(engine) as session:
        set_system_context(session)
        stores = session.exec(select(Store)).all()
        for store in stores:
            set_tenant_context(session, str(store.tenant_id), is_admin=True)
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
        set_tenant_context(session, str(store.tenant_id), is_admin=True)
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
            errors = list(bundle.meta.get("errors") or []) + validate_bundle(bundle)
            rows = sum(
                len(getattr(bundle, name))
                for name in ("orders", "order_items", "inventory", "ad_spend", "shipments", "products")
            )
            if errors:
                batch = IngestBatch(
                    tenant_id=store.tenant_id,
                    store_id=sid,
                    kind=connector_name,
                    filename=None,
                    row_count=0,
                    errors=errors[:500],
                )
                session.add(batch)
                write_audit(
                    session,
                    tenant_id=store.tenant_id,
                    store_id=store.id,
                    action="connector.sync_rejected",
                    resource_type="connector",
                    resource_id=connector_name,
                    details={"error_count": len(errors), "error_sample": errors[:5]},
                )
                session.commit()
                return {
                    "ok": False,
                    "error": "canonical_validation_failed",
                    "batch_id": str(batch.id),
                    "error_count": len(errors),
                }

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
            batch = IngestBatch(
                tenant_id=store.tenant_id,
                store_id=sid,
                kind=connector_name,
                filename=None,
                row_count=rows,
                errors=[],
            )
            session.add_all([cfg, batch])
            write_audit(
                session,
                tenant_id=store.tenant_id,
                store_id=store.id,
                action="connector.sync",
                resource_type="connector",
                resource_id=connector_name,
                details={
                    "ok": True,
                    "batch_id": str(batch.id),
                    "orders": len(bundle.orders),
                    "order_items": len(bundle.order_items),
                    "shipments": len(bundle.shipments),
                    "ad_spend": len(bundle.ad_spend),
                    "inventory": len(bundle.inventory),
                    "products": len(bundle.products),
                    "source_meta": {
                        key: value for key, value in bundle.meta.items()
                        if key in {
                            "source", "api_version_requested", "api_version_used",
                            "api_version_fallback_detected", "truncated", "limitations",
                            "history_window_days", "max_records", "pages_fetched",
                        }
                    },
                },
            )
            session.commit()
            return {"ok": True, "rows": rows, "batch_id": str(batch.id), "meta": bundle.meta}
        except Exception as exc:
            session.rollback()
            set_system_context(session)
            set_tenant_context(session, str(store.tenant_id), is_admin=True)
            write_audit(
                session,
                tenant_id=store.tenant_id,
                store_id=store.id,
                action="connector.sync_failed",
                resource_type="connector",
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
        set_tenant_context(session, str(store.tenant_id), is_admin=True)
        data, _, filename = monthly_report(session, store, month, fmt)
        return {"ok": True, "bytes": len(data), "filename": filename}
