from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import AliasChoices, BaseModel, Field
from sqlmodel import select

from backend.app.api.deps import CurrentUser, SessionDep
from backend.app.core.audit import write_audit
from backend.app.core.encryption import encrypt_credentials
from backend.app.core.integrations import (
    ask_team,
    creative,
    guard_check,
    scrub_text,
    translate_constraints,
)
from backend.app.models import (
    ChangelogEntry,
    ClientMessage,
    ConnectorConfig,
    Recommendation,
    RecommendationStatus,
    StoreDataSnapshot,
    StoreStateCache,
    WeeklyPlan,
    UserRole,
)
from backend.app.services import access, dashboard, ingest, plans, reports
from backend.app.services.localization import (
    localize_changelog,
    localize_plan,
    localize_recommendation_payload,
    upload_error_english,
)
from backend.app.services import export_ads as ads_export_service
from backend.app.services.state_builder import build_store_state
from backend.app.tasks import sync_connector_task
from connectors.registry import ADAPTERS

router = APIRouter(prefix="/stores", tags=["stores"])
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
WRITE_ROLES = {UserRole.store_owner, UserRole.operator}
PLANNER_ROLES = {UserRole.store_owner, UserRole.media_buyer, UserRole.operator}
APPROVER_ROLES = {UserRole.store_owner, UserRole.media_buyer}


def _validate_connector_credentials(name: str, credentials: dict[str, Any]) -> None:
    required = {
        "woocommerce": ("store_url", "consumer_key", "consumer_secret"),
        "shopify": ("shop_domain", "access_token"),
        "bosta": ("api_key",),
        "csv_sheets": ("sheet_csv_url",),
    }
    if name == "easyorders":
        if not (credentials.get("access_token") or credentials.get("api_key")):
            raise HTTPException(status_code=422, detail="EasyOrders يحتاج access_token.")
        return
    missing = [
        key for key in required.get(name, ())
        if not str(credentials.get(key) or "").strip()
    ]
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"بيانات اعتماد الموصل ناقصة: {', '.join(missing)}",
        )


def _trace_for_frontend(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=1):
        normalized.append({
            "agent": str(row.get("agent") or row.get("role") or "agent"),
            "role": str(row.get("role") or row.get("agent") or "agent"),
            "step": index,
            "content_summary": str(row.get("content_summary") or "")[:200],
            "tokens_in": int(row.get("tokens_in") or 0),
            "tokens_out": int(row.get("tokens_out") or 0),
            "cached": bool(row.get("cached")),
            "model": str(row.get("model") or "unknown"),
            "cost_usd": float(row.get("cost_usd") or 0),
        })
    return normalized


class StoreOut(BaseModel):
    id: uuid.UUID
    name: str
    niche: str = ""
    slug: str
    tenant_id: uuid.UUID
    currency: str
    weekly_budget: float


class MessageBody(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=4000,
        validation_alias=AliasChoices("message", "text"),
    )


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    kind: Literal["diagnosis", "creative"] = "diagnosis"


def _creative_context(session: SessionDep, store: Any) -> dict[str, Any]:
    """Return persisted plan discounts and customer constraints with their approval states."""
    plan = session.exec(
        select(WeeklyPlan)
        .where(
            WeeklyPlan.tenant_id == store.tenant_id,
            WeeklyPlan.store_id == store.id,
        )
        .order_by(WeeklyPlan.created_at.desc())
    ).first()
    decision = (plan.decision or {}) if plan else {}
    selected_discounts = [
        dict(item) for item in (decision.get("discounts") or [])
        if isinstance(item, dict) and item.get("product_id") is not None
    ]

    customer_messages = session.exec(
        select(ClientMessage)
        .where(
            ClientMessage.tenant_id == store.tenant_id,
            ClientMessage.store_id == store.id,
        )
        .order_by(ClientMessage.created_at.desc())
    ).all()
    customer_constraints = [
        {
            "message_id": str(message.id),
            "status": message.status,
            "constraints": dict(message.constraints or {}),
        }
        for message in customer_messages
        if isinstance(message.constraints, dict) and message.constraints
    ]
    return {
        "selected_discounts": selected_discounts,
        "customer_constraints": customer_constraints,
        "plan_week_start": plan.week_start if plan else None,
    }


class RecNote(BaseModel):
    note: str | None = None


class CashBalanceBody(BaseModel):
    cash_available: float = Field(ge=0)


class ConnectorBody(BaseModel):
    credentials: dict[str, Any] = Field(default_factory=dict)
    sync: bool = True


@router.get("")
def list_stores(session: SessionDep, user: CurrentUser) -> list[dict[str, Any]]:
    stores = access.stores_for_user(session, user)
    return [
        StoreOut(
            id=store.id,
            name=store.name,
            niche="",
            slug=store.slug,
            tenant_id=store.tenant_id,
            currency=store.currency,
            weekly_budget=float(store.weekly_budget or 0),
        ).model_dump(mode="json")
        for store in stores
    ]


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
    allowed = {
        "orders", "inventory", "products", "ad_spend", "shipments",
        "meta_report", "tiktok_report", "google_ads",
    }
    if kind not in allowed:
        raise HTTPException(status_code=400, detail=f"نوع غير مدعوم: {kind}")
    store = access.user_can_access_store(session, user, store_id, allowed_roles=WRITE_ROLES)
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="حجم الملف يتجاوز الحد المسموح وهو 20 MB")
    try:
        result = ingest.process_upload(
            session,
            store,
            kind=kind,
            filename=file.filename or "upload.csv",
            content=content,
            user_id=user.id,
        )
        localized_errors = [upload_error_english(error) for error in result.get("errors") or []]
        return {
            **result,
            "errors": localized_errors,
            "rows": int(result.get("row_count") or 0),
            "row_count": int(result.get("row_count") or 0),
        }
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ValueError, KeyError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=422, detail=f"تعذر قراءة الملف: {exc}") from exc


@router.put("/{store_id}/cash")
def set_cash_balance(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    body: CashBalanceBody,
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
        session,
        tenant_id=store.tenant_id,
        store_id=store.id,
        user_id=user.id,
        action="store.cash_balance.update",
        resource_type="store",
        resource_id=str(store.id),
        details={"cash_available": body.cash_available},
    )
    session.commit()
    return {"ok": True, "cash_available": body.cash_available}


@router.post("/{store_id}/connectors/{name}")
def configure_connector(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    name: str,
    body: ConnectorBody,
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
    if name not in upload_only:
        _validate_connector_credentials(name, body.credentials)
    row = session.exec(
        select(ConnectorConfig).where(
            ConnectorConfig.tenant_id == store.tenant_id,
            ConnectorConfig.store_id == store.id,
            ConnectorConfig.name == name,
        )
    ).first()
    encrypted = encrypt_credentials(body.credentials)
    if not row:
        row = ConnectorConfig(
            tenant_id=store.tenant_id,
            store_id=store.id,
            name=name,
            credentials_encrypted=encrypted,
        )
    else:
        row.credentials_encrypted = encrypted
    session.add(row)
    write_audit(
        session,
        tenant_id=store.tenant_id,
        store_id=store.id,
        user_id=user.id,
        action="connector.configure",
        resource_type="connector",
        resource_id=name,
        details={"sync_requested": body.sync},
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
    result = plans.get_plan(session, store, week)
    if not result.get("plan"):
        raise HTTPException(status_code=404, detail="لا توجد خطة محفوظة لهذا الأسبوع.")
    return {**localize_plan(result["plan"]), "plan_id": result.get("plan_id"), "created_at": result.get("created_at")}


@router.post("/{store_id}/plan/generate")
def generate_plan(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    week: str | None = Query(None),
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id, allowed_roles=PLANNER_ROLES)
    result = plans.generate_plan(session, store, week=week, user_id=user.id)
    return {**localize_plan(result["plan"]), "plan_id": result["plan_id"]}


@router.get("/{store_id}/recommendations")
def list_recommendations(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    status: RecommendationStatus = Query(RecommendationStatus.pending),
) -> list[dict[str, Any]]:
    store = access.user_can_access_store(session, user, store_id)
    rows = session.exec(
        select(Recommendation)
        .where(
            Recommendation.tenant_id == store.tenant_id,
            Recommendation.store_id == store.id,
            Recommendation.status == status,
        )
        .order_by(Recommendation.created_at.desc())
    ).all()
    return [
        {
            "id": str(row.id),
            "store_id": str(row.store_id),
            "kind": "budget_allocation",
            "title_ar": f"تعديل ميزانية {row.payload.get('ad_set_name') or row.ad_set_id}",
            "detail_ar": str(row.payload.get("reason_ar") or "مراجعة توزيع الميزانية المقترح."),
            **localize_recommendation_payload(ad_set_id=row.ad_set_id, payload=row.payload or {}),
            "status": row.status.value,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "ad_set_id": row.ad_set_id,
            "payload": row.payload,
            "week_start": row.week_start,
        }
        for row in rows
    ]


@router.get("/{store_id}/changelog")
def changelog(session: SessionDep, user: CurrentUser, store_id: uuid.UUID) -> list[dict[str, Any]]:
    store = access.user_can_access_store(session, user, store_id)
    rows = session.exec(
        select(ChangelogEntry)
        .where(
            ChangelogEntry.tenant_id == store.tenant_id,
            ChangelogEntry.store_id == store.id,
        )
        .order_by(ChangelogEntry.created_at.desc())
    ).all()
    return [
        {
            "id": str(row.id),
            "at": row.created_at.isoformat() if row.created_at else "",
            "actor": str(row.user_id) if row.user_id else "system",
            "action_ar": row.summary_ar,
            "payload_summary_ar": str(
                (row.details or {}).get("note") or (row.details or {}).get("summary") or ""
            ),
            "action_en": localize_changelog(row.action, row.details)[0],
            "payload_summary_en": localize_changelog(row.action, row.details)[1],
            "action": row.action,
            "details": row.details,
        }
        for row in rows
    ]


@router.get("/{store_id}/export/ads-manager.csv")
def export_ads(session: SessionDep, user: CurrentUser, store_id: uuid.UUID) -> Response:
    store = access.user_can_access_store(session, user, store_id)
    content = ads_export_service.ads_manager_csv(session, store)
    return Response(
        content=content,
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
    try:
        guard = guard_check(body.message)
        if guard.get("allowed") is False or guard.get("safe") is False:
            raise HTTPException(
                status_code=400,
                detail=guard.get("reason_ar") or guard.get("reasons") or "رسالة مرفوضة",
            )
        safe_message = scrub_text(body.message)
        state = build_store_state(session, store)
        constraints = translate_constraints(
            safe_message,
            state,
            tenant_id=str(store.tenant_id),
        )
    except HTTPException:
        raise
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="تعذر تحويل الرسالة إلى قيود آمنة.") from exc

    if constraints.get("stub"):
        raise HTTPException(status_code=503, detail="خدمة تحويل الرسائل إلى قيود غير متاحة حاليًا.")
    row = ClientMessage(
        tenant_id=store.tenant_id,
        store_id=store.id,
        user_id=user.id,
        message=safe_message,
        constraints=constraints,
        guard_result=guard,
        status="pending_approval",
    )
    session.add(row)
    write_audit(
        session,
        tenant_id=store.tenant_id,
        store_id=store.id,
        user_id=user.id,
        action="client_message.submit",
        resource_type="client_message",
        resource_id=str(row.id),
        details={"status": "pending_approval", "message_length": len(safe_message)},
    )
    session.commit()
    return {"ok": True, "id": str(row.id), "constraints": constraints, "status": row.status}


@router.post("/{store_id}/ask")
def ask_store(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    body: AskBody,
) -> dict[str, Any]:
    store = access.user_can_access_store(session, user, store_id)
    try:
        guard = guard_check(body.question)
        if guard.get("allowed") is False or guard.get("safe") is False:
            raise HTTPException(
                status_code=400,
                detail=guard.get("reason_ar") or guard.get("reasons") or "الطلب مرفوض",
            )
        safe_question = scrub_text(body.question)
        state = build_store_state(session, store)
        if body.kind == "creative":
            creative_context = _creative_context(session, store)
            result = creative(
                safe_question,
                state,
                tenant_id=str(store.tenant_id),
                selected_discounts=creative_context["selected_discounts"],
                customer_constraints=creative_context["customer_constraints"],
            )
            if result.get("blocked"):
                raise HTTPException(status_code=400, detail="تم حظر الطلب بواسطة فحص الأمان.")
            trace = _trace_for_frontend(result.get("trace") or [])
            angles_ar = result.get("angles_ar") or result.get("angles") or []
            offers_ar = result.get("offers_ar") or result.get("offers") or []
            angles_en = result.get("angles_en") or []
            offers_en = result.get("offers_en") or []
            return {
                "causes_ranked": [],
                "recommendation_ar": " | ".join(str(item) for item in angles_ar + offers_ar),
                "recommendation_en": " | ".join(str(item) for item in angles_en + offers_en)
                or "The creative agent did not return an English version.",
                "agent_trace": trace,
                "tokens": {
                    "in": sum(int(item.get("tokens_in") or 0) for item in trace),
                    "out": sum(int(item.get("tokens_out") or 0) for item in trace),
                    "cached": sum(int(item.get("tokens_cached") or 0) for item in trace),
                },
                "cost_usd": float(result.get("cost") or 0),
                "mode": "creative",
            }

        result = ask_team(
            safe_question,
            state,
            mode=None,
            tenant_id=str(store.tenant_id),
        )
    except HTTPException:
        raise
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if result.get("blocked"):
        raise HTTPException(status_code=400, detail="تم حظر الطلب بواسطة فحص الأمان.")
    if result.get("stub"):
        raise HTTPException(status_code=503, detail="خدمة الوكلاء غير متاحة حاليًا.")
    response = {
        "causes_ranked": result.get("causes_ranked") or [],
        "recommendation_ar": result.get("recommendation_ar") or "",
        "recommendation_en": result.get("recommendation_en") or "The diagnosis team did not return an English recommendation.",
        "agent_trace": _trace_for_frontend(result.get("agent_trace") or []),
        "tokens": result.get("tokens") or {"in": 0, "out": 0, "cached": 0},
        "cost_usd": float(result.get("cost_usd") or 0),
        "mode": result.get("mode") or "d0",
    }
    if result.get("replay_id"):
        response["replay_id"] = result["replay_id"]
    return response


@router.get("/{store_id}/reports/monthly")
def monthly_report(
    session: SessionDep,
    user: CurrentUser,
    store_id: uuid.UUID,
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    format: Literal["html", "pdf"] = Query("html"),
    language: Literal["ar", "en"] = Query("ar"),
) -> Response:
    store = access.user_can_access_store(session, user, store_id)
    try:
        data, media, filename = reports.monthly_report(session, store, month, format, language=language)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


rec_router = APIRouter(tags=["recommendations"])


def _recommendation_response(rec: Recommendation) -> dict[str, Any]:
    return {
        "id": str(rec.id),
        "store_id": str(rec.store_id),
        "kind": "budget_allocation",
        "title_ar": f"تعديل ميزانية {rec.payload.get('ad_set_name') or rec.ad_set_id}",
        "detail_ar": str(rec.payload.get("reason_ar") or "مراجعة توزيع الميزانية المقترح."),
        **localize_recommendation_payload(ad_set_id=rec.ad_set_id, payload=rec.payload or {}),
        "status": rec.status.value,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "ad_set_id": rec.ad_set_id,
        "payload": rec.payload,
        "week_start": rec.week_start,
    }


@rec_router.post("/recommendations/{rid}/approve")
def approve_rec(
    session: SessionDep,
    user: CurrentUser,
    rid: uuid.UUID,
    body: RecNote | None = None,
) -> dict[str, Any]:
    recommendation = session.get(Recommendation, rid)
    if not recommendation:
        raise HTTPException(status_code=404, detail="التوصية غير موجودة")
    access.user_can_access_store(
        session,
        user,
        recommendation.store_id,
        allowed_roles=APPROVER_ROLES,
    )
    plans.approve_recommendation(session, recommendation, user.id, body.note if body else None)
    session.commit()
    return _recommendation_response(recommendation)


@rec_router.post("/recommendations/{rid}/reject")
def reject_rec(
    session: SessionDep,
    user: CurrentUser,
    rid: uuid.UUID,
    body: RecNote,
) -> dict[str, Any]:
    if not body.note:
        raise HTTPException(status_code=400, detail="الملاحظة مطلوبة عند الرفض")
    recommendation = session.get(Recommendation, rid)
    if not recommendation:
        raise HTTPException(status_code=404, detail="التوصية غير موجودة")
    access.user_can_access_store(
        session,
        user,
        recommendation.store_id,
        allowed_roles=APPROVER_ROLES,
    )
    plans.reject_recommendation(session, recommendation, user.id, body.note)
    session.commit()
    return _recommendation_response(recommendation)
