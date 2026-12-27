from __future__ import annotations

import csv
import io

from sqlmodel import Session, select

from backend.app.models import Recommendation, RecommendationStatus, Store, StoreDataSnapshot


def ads_manager_csv(session: Session, store: Store) -> str:
    approved = session.exec(
        select(Recommendation).where(
            Recommendation.tenant_id == store.tenant_id,
            Recommendation.store_id == store.id,
            Recommendation.status == RecommendationStatus.approved,
        )
    ).all()
    snapshot = session.exec(
        select(StoreDataSnapshot).where(
            StoreDataSnapshot.tenant_id == store.tenant_id,
            StoreDataSnapshot.store_id == store.id,
        )
    ).first()
    campaign_by_ad_set: dict[str, str] = {}
    for row in (snapshot.payload if snapshot else {}).get("ad_spend") or []:
        ad_set_id = str(row.get("ad_set_id") or row.get("ad_set_name") or "")
        if row.get("campaign_id"):
            campaign_by_ad_set[ad_set_id] = str(row["campaign_id"])

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Ad Set ID", "Campaign ID", "Daily Budget", "Currency", "Action", "Note"])
    for recommendation in approved:
        payload = recommendation.payload or {}
        weekly_budget = float(payload.get("budget") or 0)
        writer.writerow([
            recommendation.ad_set_id,
            payload.get("campaign_id") or campaign_by_ad_set.get(recommendation.ad_set_id, ""),
            round(weekly_budget / 7.0, 2),
            store.currency,
            "UPDATE_BUDGET",
            recommendation.note or payload.get("reason_ar", ""),
        ])
    return output.getvalue()
