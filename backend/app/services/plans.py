from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlmodel import Session, select

from backend.app.core.audit import write_audit
from backend.app.core.integrations import plan_week
from backend.app.models import ChangelogEntry, Recommendation, RecommendationStatus, Store, WeeklyPlan
from backend.app.services.flags import effective_engine
from backend.app.services.state_builder import build_store_state, save_plan
from contracts import validate as validate_contract


def get_plan(session: Session, store: Store, week: str | None) -> dict[str, Any]:
    stmt = select(WeeklyPlan).where(WeeklyPlan.store_id == store.id)
    if week:
        stmt = stmt.where(WeeklyPlan.week_start == week)
    stmt = stmt.order_by(WeeklyPlan.created_at.desc())  # type: ignore[arg-type]
    plan = session.exec(stmt).first()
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
    state = build_store_state(session, store, week=week)
    engine = effective_engine(session)
    decision = plan_week(state, constraints=constraints, engine=engine)
    decision["store_id"] = str(store.id)
    validate_contract("decision", decision)
    plan = save_plan(session, store, decision)
    _sync_recommendations(session, store, decision)
    write_audit(
        session,
        tenant_id=store.tenant_id,
        store_id=store.id,
        user_id=user_id,
        action="plan.generate",
        resource_type="weekly_plan",
        resource_id=str(plan.id),
        details={"engine": engine, "week_start": decision["week_start"]},
    )
    session.commit()
    return {"plan": decision, "plan_id": str(plan.id)}


def _sync_recommendations(session: Session, store: Store, decision: dict[str, Any]) -> None:
    for alloc in decision.get("allocations") or []:
        rec = Recommendation(
            tenant_id=store.tenant_id,
            store_id=store.id,
            week_start=decision["week_start"],
            ad_set_id=alloc["ad_set_id"],
            status=RecommendationStatus.pending,
            payload=alloc,
        )
        session.add(rec)


def approve_recommendation(
    session: Session,
    rec: Recommendation,
    user_id: uuid.UUID,
    note: str | None = None,
) -> Recommendation:
    rec.status = RecommendationStatus.approved
    rec.note = note
    rec.resolved_at = datetime.now(UTC)
    session.add(
        ChangelogEntry(
            tenant_id=rec.tenant_id,
            store_id=rec.store_id,
            user_id=user_id,
            action="recommendation.approve",
            summary_ar=f"تمت الموافقة على تعديل ميزانية {rec.ad_set_id}",
            details={"recommendation_id": str(rec.id), "note": note, "payload": rec.payload},
        )
    )
    session.add(rec)
    return rec


def reject_recommendation(
    session: Session,
    rec: Recommendation,
    user_id: uuid.UUID,
    note: str,
) -> Recommendation:
    rec.status = RecommendationStatus.rejected
    rec.note = note
    rec.resolved_at = datetime.now(UTC)
    session.add(
        ChangelogEntry(
            tenant_id=rec.tenant_id,
            store_id=rec.store_id,
            user_id=user_id,
            action="recommendation.reject",
            summary_ar=f"تم رفض تعديل ميزانية {rec.ad_set_id}",
            details={"recommendation_id": str(rec.id), "note": note},
        )
    )
    session.add(rec)
    return rec