from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from jsonschema.exceptions import ValidationError as JSONSchemaValidationError
from sqlmodel import Session, select

from backend.app.core.audit import write_audit
from backend.app.core.integrations import plan_week
from backend.app.models import ChangelogEntry, Recommendation, RecommendationStatus, Store, WeeklyPlan
from backend.app.services.flags import effective_engine
from backend.app.services.state_builder import build_store_state, save_plan
from contracts import validate as validate_contract


def get_plan(session: Session, store: Store, week: str | None) -> dict[str, Any]:
    statement = select(WeeklyPlan).where(
        WeeklyPlan.tenant_id == store.tenant_id,
        WeeklyPlan.store_id == store.id,
    )
    if week:
        statement = statement.where(WeeklyPlan.week_start == week)
    plan = session.exec(statement.order_by(WeeklyPlan.created_at.desc())).first()
    if not plan:
        return {"plan": None}
    return {"plan": plan.decision, "plan_id": str(plan.id), "created_at": plan.created_at}


def generate_plan(
    session: Session,
    store: Store,
    *,
    week: str | None,
    user_id: uuid.UUID | None,
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        state = build_store_state(session, store, week=week)
        engine = effective_engine(session)
        decision = plan_week(state, constraints=constraints, engine=engine)
        decision["store_id"] = str(store.id)
        validate_contract("decision", decision)
    except HTTPException:
        raise
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ValueError, KeyError, TypeError, JSONSchemaValidationError) as exc:
        raise HTTPException(status_code=422, detail=f"تعذر إنشاء الخطة من البيانات الحالية: {exc}") from exc

    validator = decision.get("validator") or {}
    if validator.get("passed") is not True:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "رفض حفظ الخطة لأن مدقق القيود لم ينجح",
                "violations": validator.get("violations") or [],
            },
        )

    old_pending = session.exec(
        select(Recommendation).where(
            Recommendation.tenant_id == store.tenant_id,
            Recommendation.store_id == store.id,
            Recommendation.week_start == decision["week_start"],
            Recommendation.status == RecommendationStatus.pending,
        )
    ).all()
    superseded_ids = [str(rec.id) for rec in old_pending]
    for rec in old_pending:
        session.delete(rec)

    plan = save_plan(session, store, decision)
    _sync_recommendations(session, store, decision)
    write_audit(
        session, tenant_id=store.tenant_id, store_id=store.id, user_id=user_id,
        action="plan.generate", resource_type="weekly_plan", resource_id=str(plan.id),
        details={
            "engine": engine,
            "week_start": decision["week_start"],
            "superseded_pending_recommendations": superseded_ids,
        },
    )
    session.commit()
    return {"plan": decision, "plan_id": str(plan.id)}


def _sync_recommendations(session: Session, store: Store, decision: dict[str, Any]) -> None:
    for allocation in decision.get("allocations") or []:
        session.add(Recommendation(
            tenant_id=store.tenant_id, store_id=store.id,
            week_start=decision["week_start"], ad_set_id=allocation["ad_set_id"],
            status=RecommendationStatus.pending, payload=allocation,
        ))


def approve_recommendation(
    session: Session,
    rec: Recommendation,
    user_id: uuid.UUID,
    note: str | None = None,
) -> Recommendation:
    _ensure_pending(rec)
    rec.status = RecommendationStatus.approved
    rec.note = note
    rec.resolved_at = datetime.now(UTC)
    session.add(ChangelogEntry(
        tenant_id=rec.tenant_id, store_id=rec.store_id, user_id=user_id,
        action="recommendation.approve",
        summary_ar=f"تمت الموافقة على تعديل ميزانية {rec.ad_set_id}",
        details={"recommendation_id": str(rec.id), "note": note, "payload": rec.payload},
    ))
    write_audit(
        session, tenant_id=rec.tenant_id, store_id=rec.store_id, user_id=user_id,
        action="recommendation.approve", resource_type="recommendation",
        resource_id=str(rec.id),
        details={"week_start": rec.week_start, "ad_set_id": rec.ad_set_id, "note": note},
    )
    session.add(rec)
    return rec


def reject_recommendation(
    session: Session,
    rec: Recommendation,
    user_id: uuid.UUID,
    note: str,
) -> Recommendation:
    _ensure_pending(rec)
    rec.status = RecommendationStatus.rejected
    rec.note = note
    rec.resolved_at = datetime.now(UTC)
    session.add(ChangelogEntry(
        tenant_id=rec.tenant_id, store_id=rec.store_id, user_id=user_id,
        action="recommendation.reject",
        summary_ar=f"تم رفض تعديل ميزانية {rec.ad_set_id}",
        details={"recommendation_id": str(rec.id), "note": note},
    ))
    write_audit(
        session, tenant_id=rec.tenant_id, store_id=rec.store_id, user_id=user_id,
        action="recommendation.reject", resource_type="recommendation",
        resource_id=str(rec.id),
        details={"week_start": rec.week_start, "ad_set_id": rec.ad_set_id, "note": note},
    )
    session.add(rec)
    return rec


def _ensure_pending(rec: Recommendation) -> None:
    if rec.status != RecommendationStatus.pending:
        raise HTTPException(status_code=409, detail=f"لا يمكن تغيير توصية حالتها الحالية {rec.status.value}")
