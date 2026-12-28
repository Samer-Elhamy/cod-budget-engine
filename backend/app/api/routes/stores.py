from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlmodel import select

from backend.app.api.deps import CurrentUser, SessionDep
from backend.app.core.audit import write_audit
from backend.app.core.encryption import encrypt_credentials
from backend.app.core.integrations import ask_team, creative, guard_check, translate_constraints
from backend.app.models import (
    ChangelogEntry, ClientMessage, ConnectorConfig, Recommendation,
    RecommendationStatus, StoreDataSnapshot, StoreStateCache, UserRole,
)
from backend.app.services import access, dashboard, ingest, plans, reports
from backend.app.services import export_ads as ads_export_service
from backend.app.services.state_builder import build_store_state
from backend.app.tasks import sync_connector_task
from connectors.registry import ADAPTERS

router = APIRouter(prefix="/stores", tags=["stores"])
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
WRITE_ROLES = {UserRole.store_owner, UserRole.operator}
PLANNER_ROLES = {UserRole.store_owner, UserRole.media_buyer, UserRole.operator}
APPROVER_ROLES = {UserRole.store_owner, UserRole.media_buyer}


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


class CashBalanceBody(BaseModel):
    cash_available: float = Field(ge=0)


class ConnectorBody(BaseModel):
    credentials: dict[str, Any] = Field(default_factory=dict)
    sync: bool = True


@router.get("")
def list_stores(session: SessionDep, user: CurrentUser) -> dict[str, Any]:
    stores = access.stores_for_user(session, user)
    return {
        "data": [
            StoreOut(
                id=store.id, name=store.name, slug=store.slug,
                tenant_id=store.tenant_id, currency=store.currency,
                weekly_budget=store.weekly_budget,
            )
            for store in stores
        ],
        "count": len(stores),
    }


@router.get("/{store_id}/dashboard")
def get_dashboard(session: SessionDep, user: CurrentUser, store_id: uuid.UUID) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    return dashboard.store_dashboard(session, store)


@router.post("/{store_id}/uploads/{kind}")
async def upload_file(
    session: SessionDep, user: CurrentUser, store_id: uuid.UUID,
    kind: str, file: UploadFile = File(...),
) -> dict[str, Any]:
    allowed = {"orders", "inventory", "products", "ad_spend", "shipments", "meta_report", "tiktok_report"}
    if kind not in allowed:
        raise HTTPException(status_code=400, detail=f"نوع غير مدعوم: {kind}")
    store = access.user_can_access_store(session, user, store_id, allowed_roles=WRITE_ROLES)
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="حجم الملف يتجاوز الحد المسموح وهو 20 MB")
    try:
        return ingest.process_upload(
            session, store, kind=kind, filename=file.filename or "upload.csv",
            content=content, user_id=user.id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ValueError, KeyError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=422, detail=f"تعذر قراءة الملف: {exc}") from exc


@router.put("/{store_id}/cash")
def set_cash_balance(
    session: SessionDep, user: CurrentUser, store_id: uuid.UUID, body: CashBalanceBody,
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id, allowed_roles=WRITE_ROLES)
    snapshot = session.exec(
        select(StoreDataSnapshot).where(
            StoreDataSnapshot.tenant_id == store.tenant_id,
            StoreDataSnapshot.store_id == store.id,
        )
    ).first()
    if not snapshot:
        snapshot = StoreDataSnapshot(tenant_id=store.tenant_id, store_id=store.id, payload={})
        session.add(snapshot)
    snapshot.payload = {**(snapshot.payload or {}), "cash_available": body.cash_available}
    cache = session.get(StoreStateCache, store.id)
    if cache:
        session.delete(cache)
    write_audit(
        session, tenant_id=store.tenant_id, store_id=store.id, user_id=user.id,
        action="store.cash_balance.update", resource_type="store",
        resource_id=str(store.id), details={"cash_available": body.cash_available},
    )
    session.commit()
    return {"ok": True, "cash_available": body.cash_available}


@router.post("/{store_id}/connectors/{name}")
def configure_connector(
    session: SessionDep, user: CurrentUser, store_id: uuid.UUID,
    name: str, body: ConnectorBody,
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id, allowed_roles=WRITE_ROLES)
    if name not in ADAPTERS:
        raise HTTPException(status_code=400, detail=f"موصل غير معروف: {name}")
    upload_only = {"meta", "google", "tiktok_csv"}
    if body.sync and name in upload_only:
        raise HTTPException(
            status_code=422,
            detail="هذا الموصل يستقبل ملفات CSV مرفوعة فقط ولا يدعم المزامنة المباشرة.",
        )
    row = session.exec(
        select(ConnectorConfig).where(
            ConnectorConfig.tenant_id == store.tenant_id,
            ConnectorConfig.store_id == store.id,
            ConnectorConfig.name == name,
        )
    ).first()
    if not row:
        row = ConnectorConfig(
            tenant_id=store.tenant_id, store_id=store.id,
            name=name, credentials_encrypted=encrypt_credentials(body.credentials),
        )
    else:
        row.credentials_encrypted = encrypt_credentials(body.credentials)
    session.add(row)
    write_audit(
        session, tenant_id=store.tenant_id, store_id=store.id, user_id=user.id,
        action="connector.configure", resource_type="connector", resource_id=name,
        details={"sync_requested": body.sync},
    )
    session.commit()
    if body.sync:
        sync_connector_task.delay(str(store.id), name)
    return {"ok": True, "connector": name, "sync_queued": body.sync}


@router.get("/{store_id}/plan")
def get_plan(
    session: SessionDep, user: CurrentUser, store_id: uuid.UUID,
    week: str | None = Query(None),
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    return plans.get_plan(session, store, week)


@router.post("/{store_id}/plan/generate")
def generate_plan(
    session: SessionDep, user: CurrentUser, store_id: uuid.UUID,
    week: str | None = Query(None),
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id, allowed_roles=PLANNER_ROLES)
    return plans.generate_plan(session, store, week=week, user_id=user.id)


@router.get("/{store_id}/recommendations")
def list_recommendations(
    session: SessionDep, user: CurrentUser, store_id: uuid.UUID,
    status: RecommendationStatus = Query(RecommendationStatus.pending),
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    rows = session.exec(
        select(Recommendation).where(
            Recommendation.tenant_id == store.tenant_id,
            Recommendation.store_id == store.id,
            Recommendation.status == status,
        )
    ).all()
    return {
        "data": [
            {
                "id": str(row.id), "ad_set_id": row.ad_set_id,
                "status": row.status.value, "payload": row.payload,
                "week_start": row.week_start,
            }
            for row in rows
        ],
        "count": len(rows),
    }


@router.get("/{store_id}/changelog")
def changelog(session: SessionDep, user: CurrentUser, store_id: uuid.UUID) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    rows = session.exec(
        select(ChangelogEntry)
        .where(
            ChangelogEntry.tenant_id == store.tenant_id,
            ChangelogEntry.store_id == store.id,
        )
        .order_by(ChangelogEntry.created_at.desc())
    ).all()
    return {
        "data": [
            {
                "id": str(row.id), "action": row.action,
                "summary_ar": row.summary_ar, "details": row.details,
                "created_at": row.created_at,
            }
            for row in rows
        ]
    }


@router.get("/{store_id}/export/ads-manager.csv")
def export_ads(session: SessionDep, user: CurrentUser, store_id: uuid.UUID) -> Response:
    store = access.user_can_access_store(session, user, store_id)
    content = ads_export_service.ads_manager_csv(session, store)
    return Response(
        content=content, media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=ads-manager-bulk.csv"},
    )


@router.post("/{store_id}/messages")
def client_message(
    session: SessionDep, user: CurrentUser, store_id: uuid.UUID, body: MessageBody,
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    try:
        guard = guard_check(body.message)
        if not guard.get("allowed", True):
            raise HTTPException(status_code=400, detail=guard.get("reason_ar", "رسالة مرفوضة"))
        state = build_store_state(session, store)
        constraints = translate_constraints(
            body.message, state, tenant_id=str(store.tenant_id)
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if constraints.get("stub"):
        raise HTTPException(status_code=503, detail="خدمة تحويل الرسائل إلى قيود غير متاحة حاليًا.")
    row = ClientMessage(
        tenant_id=store.tenant_id, store_id=store.id, user_id=user.id,
        message=body.message, constraints=constraints, guard_result=guard,
        status="pending_approval",
    )
    session.add(row)
    session.commit()
    return {"id": str(row.id), "constraints": constraints, "status": row.status}


@router.post("/{store_id}/ask")
def ask_store(
    session: SessionDep, user: CurrentUser, store_id: uuid.UUID, body: AskBody,
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    state = build_store_state(session, store)
    try:
        if body.kind == "creative":
            creative_result = creative(
                body.question, state, tenant_id=str(store.tenant_id)
            )
            if creative_result.get("blocked"):
                raise HTTPException(status_code=400, detail="تم حظر الطلب لأسباب أمنية.")
            traces = creative_result.get("trace") or []
            tokens_in = sum(int(item.get("tokens_in", 0)) for item in traces)
            tokens_out = sum(int(item.get("tokens_out", 0)) for item in traces)
            cached_tokens = sum(
                int(item.get("tokens_in", 0)) + int(item.get("tokens_out", 0))
                for item in traces if item.get("cached")
            )
            ideas = [
                *(str(item) for item in creative_result.get("angles") or []),
                *(str(item) for item in creative_result.get("offers") or []),
            ]
            result = {
                "causes_ranked": [],
                "recommendation_ar": "\\n".join(ideas) or "لم ينتج الفريق أفكارًا صالحة.",
                "agent_trace": traces,
                "tokens": {"in": tokens_in, "out": tokens_out, "cached": cached_tokens},
                "cost_usd": float(creative_result.get("cost", 0.0)),
                "mode": "creative",
            }
            return {"kind": "creative", "diagnosis": result}

        result = ask_team(body.question, state, mode=None, tenant_id=str(store.tenant_id))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if result.get("stub"):
        raise HTTPException(status_code=503, detail="خدمة الوكلاء غير متاحة حاليًا.")
    return {"kind": "diagnosis", "diagnosis": result}


@router.get("/{store_id}/reports/monthly")
def monthly_report(
    session: SessionDep, user: CurrentUser, store_id: uuid.UUID,
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    format: Literal["html", "pdf"] = Query("html"),
) -> Response:
    store = access.user_can_access_store(session, user, store_id)
    data, media, filename = reports.monthly_report(session, store, month, format)
    return Response(
        content=data, media_type=media,
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


rec_router = APIRouter(tags=["recommendations"])


@rec_router.post("/recommendations/{rid}/approve")
def approve_rec(
    session: SessionDep, user: CurrentUser, rid: uuid.UUID, body: RecNote,
) -> dict[str, Any]:
    recommendation = session.get(Recommendation, rid)
    if not recommendation:
        raise HTTPException(status_code=404, detail="التوصية غير موجودة")
    access.user_can_access_store(
        session, user, recommendation.store_id, allowed_roles=APPROVER_ROLES,
    )
    plans.approve_recommendation(session, recommendation, user.id, body.note)
    session.commit()
    return {"id": str(recommendation.id), "status": recommendation.status.value}


@rec_router.post("/recommendations/{rid}/reject")
def reject_rec(
    session: SessionDep, user: CurrentUser, rid: uuid.UUID, body: RecNote,
) -> dict[str, Any]:
    if not body.note:
        raise HTTPException(status_code=400, detail="الملاحظة مطلوبة عند الرفض")
    recommendation = session.get(Recommendation, rid)
    if not recommendation:
        raise HTTPException(status_code=404, detail="التوصية غير موجودة")
    access.user_can_access_store(
        session, user, recommendation.store_id, allowed_roles=APPROVER_ROLES,
    )
    plans.reject_recommendation(session, recommendation, user.id, body.note)
    session.commit()
    return {"id": str(recommendation.id), "status": recommendation.status.value}
