from __future__ import annotations

import csv
import io

from sqlmodel import Session, select

from backend.app.models import Recommendation, RecommendationStatus, Store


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
    for rec in recs:
        payload = rec.payload or {}
        writer.writerow(
            [
                rec.ad_set_id,
                payload.get("campaign_id", ""),
                payload.get("budget", ""),
                "UPDATE_BUDGET",
                rec.note or payload.get("reason_ar", ""),
            ]
        )
    return buf.getvalue()