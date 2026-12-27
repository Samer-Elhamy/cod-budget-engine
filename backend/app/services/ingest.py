from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlmodel import Session, select

from backend.app.core.audit import write_audit
from backend.app.models import IngestBatch, Store, StoreDataSnapshot, StoreStateCache
from connectors.registry import get_adapter, merge_bundles

KIND_TO_ADAPTER = {
    "orders": "csv_sheets",
    "inventory": "csv_sheets",
    "products": "csv_sheets",
    "ad_spend": "csv_sheets",
    "shipments": "csv_sheets",
    "meta_report": "meta",
    "tiktok_report": "tiktok_csv",
}


def process_upload(
    session: Session,
    store: Store,
    *,
    kind: str,
    filename: str,
    content: bytes,
    user_id: uuid.UUID | None,
) -> dict[str, Any]:
    adapter_name = KIND_TO_ADAPTER.get(kind)
    if not adapter_name:
        raise ValueError(f"نوع بيانات غير مدعوم: {kind}")
    bundle = get_adapter(adapter_name).parse_upload(content, filename, kind)
    errors = list(bundle.meta.get("errors") or [])
    if errors:
        batch = IngestBatch(
            tenant_id=store.tenant_id, store_id=store.id, kind=kind,
            filename=filename, row_count=0, errors=errors,
        )
        session.add(batch)
        session.commit()
        return {"ok": False, "errors": errors, "batch_id": str(batch.id)}

    snapshot = session.exec(
        select(StoreDataSnapshot).where(
            StoreDataSnapshot.tenant_id == store.tenant_id,
            StoreDataSnapshot.store_id == store.id,
        )
    ).first()
    if not snapshot:
        snapshot = StoreDataSnapshot(tenant_id=store.tenant_id, store_id=store.id, payload={})
        session.add(snapshot)

    # Reassign JSON so SQLAlchemy persists mutations instead of keeping an untracked dict.
    merged_payload = dict(snapshot.payload or {})
    merge_bundles(merged_payload, bundle.as_dict())
    snapshot.payload = merged_payload
    snapshot.updated_at = datetime.now(UTC)

    # A seeded demo state must not shadow imported canonical records.
    cache = session.get(StoreStateCache, store.id)
    if cache:
        session.delete(cache)

    row_count = int(
        bundle.meta.get("rows")
        or len(bundle.orders)
        or len(bundle.ad_spend)
        or len(bundle.inventory)
        or len(bundle.products)
        or len(bundle.shipments)
    )
    batch = IngestBatch(
        tenant_id=store.tenant_id, store_id=store.id, kind=kind,
        filename=filename, row_count=row_count, errors=[],
    )
    session.add(batch)
    write_audit(
        session, tenant_id=store.tenant_id, store_id=store.id, user_id=user_id,
        action="upload.ingest", resource_type="ingest_batch",
        resource_id=str(batch.id), details={"kind": kind, "filename": filename, "rows": row_count},
    )
    session.commit()
    return {"ok": True, "batch_id": str(batch.id), "row_count": row_count, "errors": []}
