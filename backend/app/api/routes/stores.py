from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.app.api.deps import CurrentUser, SessionDep
from backend.app.core.audit import write_audit
from backend.app.core.encryption import encrypt_credentials
from backend.app.core.integrations import ask_team, guard_check, translate_constraints
from backend.app.models import (
    ChangelogEntry,
    ClientMessage,
    ConnectorConfig,
    Recommendation,
    RecommendationStatus,
)
from backend.app.services import access, dashboard, ingest, plans, reports
from backend.app.services import export_ads as ads_export
from backend.app.services.state_builder import build_store_state
from sqlmodel import select
from backend.app.tasks import sync_connector_task

router = APIRouter(prefix="/stores", tags=["stores"])


class StoreOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    tenant_id: uuid.UUID
    currency: str
    weekly_budget: float


class MessageBody(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    kind: Literal["diagnosis", "creative"] = "diagnosis"


class RecNote(BaseModel):
    note: str | None = None


class ConnectorBody(BaseModel):
    credentials: dict[str, Any] = Field(default_factory=dict)
    sync: bool = True


@router.get("")
def list_stores(session: SessionDep, user: CurrentUser) -> dict[str, Any]:
    stores = access.stores_for_user(session, user)
    return {
        "data": [
            StoreOut(
                id=s.id,
                name=s.name,
                slug=s.slug,
                tenant_id=s.tenant_id,
                currency=s.currency,
                weekly_budget=s.weekly_budget,
            )
            for s in stores
        ],
        "count": len(stores),
    }


@router.get("/{store_id}/dashboard")
def get_dashboard(session: SessionDep, user: CurrentUser, store_id: uuid.UUID) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    return dashboard.store_dashboard(session, store)


@router.post("/{store_id}/uploads/{kind}")
async def upload_file(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    kind: str,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    allowed = {"orders", "inventory", "ad_spend", "shipments", "meta_report", "tiktok_report"}
    if kind not in allowed:
        raise HTTPException(status_code=400, detail=f"نوع غير مدعوم: {kind}")
    store = access.user_can_access_store(session, user, store_id)
    content = await file.read()
    return ingest.process_upload(
        session,
        store,
        kind=kind,
        filename=file.filename or "upload.csv",
        content=content,
        user_id=user.id,
    )


@router.post("/{store_id}/connectors/{name}")
def configure_connector(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    name: str,
    body: ConnectorBody,
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    row = session.exec(
        select(ConnectorConfig).where(
            ConnectorConfig.store_id == store.id,
            ConnectorConfig.name == name,
        )
    ).first()
    if not row:
        row = ConnectorConfig(
            tenant_id=store.tenant_id,
            store_id=store.id,
            name=name,
            credentials_encrypted=encrypt_credentials(body.credentials),
        )
        session.add(row)
    else:
        row.credentials_encrypted = encrypt_credentials(body.credentials)
    write_audit(
        session,
        tenant_id=store.tenant_id,
        store_id=store.id,
        user_id=user.id,
        action="connector.configure",
        resource_type="connector",
        resource_id=name,
    )
    session.commit()
    if body.sync:
        sync_connector_task.delay(str(store.id), name)
    return {"ok": True, "connector": name, "sync_queued": body.sync}


@router.get("/{store_id}/plan")
def get_plan(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    week: str | None = Query(None),
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    return plans.get_plan(session, store, week)


@router.post("/{store_id}/plan/generate")
def generate_plan(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    week: str | None = Query(None),
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    return plans.generate_plan(session, store, week=week, user_id=user.id)


@router.get("/{store_id}/recommendations")
def list_recommendations(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    status: RecommendationStatus = Query(RecommendationStatus.pending),
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    recs = session.exec(
        select(Recommendation).where(
            Recommendation.store_id == store.id,
            Recommendation.status == status,
        )
    ).all()
    return {
        "data": [
            {
                "id": str(r.id),
                "ad_set_id": r.ad_set_id,
                "status": r.status.value,
                "payload": r.payload,
                "week_start": r.week_start,
            }
            for r in recs
        ],
        "count": len(recs),
    }


@router.get("/{store_id}/changelog")
def changelog(session: SessionDep, user: CurrentUser, store_id: uuid.UUID) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    rows = session.exec(
        select(ChangelogEntry)
        .where(ChangelogEntry.store_id == store.id)
        .order_by(ChangelogEntry.created_at.desc())  # type: ignore[arg-type]
    ).all()
    return {
        "data": [
            {
                "id": str(r.id),
                "action": r.action,
                "summary_ar": r.summary_ar,
                "details": r.details,
                "created_at": r.created_at,
            }
            for r in rows
        ]
    }


@router.get("/{store_id}/export/ads-manager.csv")
def export_ads(session: SessionDep, user: CurrentUser, store_id: uuid.UUID) -> Response:
    store = access.user_can_access_store(session, user, store_id)
    csv_text = ads_export.ads_manager_csv(session, store)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=ads-manager-bulk.csv"},
    )


@router.post("/{store_id}/messages")
def client_message(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    body: MessageBody,
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    guard = guard_check(body.message)
    if not guard.get("allowed", True):
        raise HTTPException(status_code=400, detail=guard.get("reason_ar", "رسالة مرفوضة"))
    state = build_store_state(session, store)
    constraints = translate_constraints(body.message, state)
    row = ClientMessage(
        tenant_id=store.tenant_id,
        store_id=store.id,
        user_id=user.id,
        message=body.message,
        constraints=constraints,
        guard_result=guard,
        status="pending_approval",
    )
    session.add(row)
    session.commit()
    return {"id": str(row.id), "constraints": constraints, "status": row.status}


@router.post("/{store_id}/ask")
def ask_store(session: SessionDep, user: CurrentUser, store_id: uuid.UUID, body: AskBody) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    state = build_store_state(session, store)
    mode = None
    result = ask_team(body.question, state, mode=mode, tenant_id=str(store.tenant_id))
    return {"kind": body.kind, "diagnosis": result}


@router.get("/{store_id}/reports/monthly")
def monthly_report(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    format: Literal["html", "pdf"] = Query("html"),
) -> Response:
    store = access.user_can_access_store(session, user, store_id)
    data, media, filename = reports.monthly_report(session, store, month, format)
    return Response(content=data, media_type=media, headers={"Content-Disposition": f'inline; filename="{filename}"'})


# Global recommendation actions (path without store prefix per spec)
rec_router = APIRouter(tags=["recommendations"])


@rec_router.post("/recommendations/{rid}/approve")
def approve_rec(session: SessionDep, user: CurrentUser, rid: uuid.UUID, body: RecNote) -> dict[str, Any]:
    rec = session.get(Recommendation, rid)
    if not rec:
        raise HTTPException(status_code=404, detail="التوصية غير موجودة")
    access.user_can_access_store(session, user, rec.store_id)
    plans.approve_recommendation(session, rec, user.id, body.note)
    session.commit()
    return {"id": str(rec.id), "status": rec.status.value}


@rec_router.post("/recommendations/{rid}/reject")
def reject_rec(session: SessionDep, user: CurrentUser, rid: uuid.UUID, body: RecNote) -> dict[str, Any]:
    if not body.note:
        raise HTTPException(status_code=400, detail="الملاحظة مطلوبة عند الرفض")
    rec = session.get(Recommendation, rid)
    if not rec:
        raise HTTPException(status_code=404, detail="التوصية غير موجودة")
    access.user_can_access_store(session, user, rec.store_id)
    plans.reject_recommendation(session, rec, user.id, body.note)
    session.commit()
    return {"id": str(rec.id), "status": rec.status.value}