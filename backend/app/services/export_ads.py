from __future__ import annotations

import csv
import io

from sqlmodel import Session, select

from backend.app.models import Recommendation, RecommendationStatus, Store, WeeklyPlan


def ads_manager_csv(session: Session, store: Store) -> str:
    recs = session.exec(
        select(Recommendation).where(
            Recommendation.store_id == store.id,
            Recommendation.status == RecommendationStatus.approved,
        )
    ).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Ad Set ID", "Campaign ID", "Daily Budget", "Action", "Note"])
    rows = _rows_from_recommendations(recs)
    if not rows:
        rows = _rows_from_latest_plan(session, store)
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def _rows_from_recommendations(recs: list[Recommendation]) -> list[list[str]]:
    rows: list[list[str]] = []
    for rec in recs:
        payload = rec.payload or {}
        rows.append(
            [
                rec.ad_set_id,
                str(payload.get("campaign_id", "")),
                str(payload.get("budget", payload.get("budget_delta", ""))),
                "UPDATE_BUDGET",
                rec.note or str(payload.get("reason_ar", "")),
            ]
        )
    return rows


def _rows_from_latest_plan(session: Session, store: Store) -> list[list[str]]:
    plan = session.exec(
        select(WeeklyPlan)
        .where(WeeklyPlan.store_id == store.id)
        .order_by(WeeklyPlan.created_at.desc())  # type: ignore[arg-type]
    ).first()
    if not plan or not plan.decision:
        return []
    rows: list[list[str]] = []
    for alloc in plan.decision.get("allocations") or []:
        ad_set_id = str(alloc.get("ad_set_id") or "")
        if not ad_set_id:
            continue
        rows.append(
            [
                ad_set_id,
                str(alloc.get("campaign_id", "")),
                str(alloc.get("budget", alloc.get("budget_delta", ""))),
                "UPDATE_BUDGET",
                str(alloc.get("reason_ar", "مسودة من آخر خطة أسبوعية")),
            ]
        )
    return rows