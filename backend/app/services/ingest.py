from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlmodel import Session, select

from backend.app.core.audit import write_audit
from backend.app.models import IngestBatch, Store, StoreDataSnapshot
from connectors.registry import get_adapter, merge_bundles


KIND_TO_ADAPTER = {
    "orders": "csv_sheets",
    "inventory": "csv_sheets",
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
    adapter_name = KIND_TO_ADAPTER.get(kind, "csv_sheets")
    adapter = get_adapter(adapter_name)
    bundle = adapter.parse_upload(content, filename, kind)
    errors = list(bundle.meta.get("errors") or [])
    if errors:
        batch = IngestBatch(
            tenant_id=store.tenant_id,
            store_id=store.id,
            kind=kind,
            filename=filename,
            row_count=0,
            errors=errors,
        )
        session.add(batch)
        session.commit()
        return {"ok": False, "errors": errors, "batch_id": str(batch.id)}

    snap = session.exec(
        select(StoreDataSnapshot).where(StoreDataSnapshot.store_id == store.id)
    ).first()
    if not snap:
        snap = StoreDataSnapshot(tenant_id=store.tenant_id, store_id=store.id, payload={})
        session.add(snap)
    merge_bundles(snap.payload, bundle.as_dict())
    snap.updated_at = datetime.now(UTC)
    batch = IngestBatch(
        tenant_id=store.tenant_id,
        store_id=store.id,
        kind=kind,
        filename=filename,
        row_count=int(bundle.meta.get("rows") or len(bundle.orders) or len(bundle.ad_spend)),
        errors=[],
    )
    session.add(batch)
    write_audit(
        session,
        tenant_id=store.tenant_id,
        store_id=store.id,
        user_id=user_id,
        action="upload.ingest",
        resource_type="ingest_batch",
        resource_id=str(batch.id),
        details={"kind": kind, "filename": filename},
    )
    session.commit()
    return {"ok": True, "batch_id": str(batch.id), "errors": []}