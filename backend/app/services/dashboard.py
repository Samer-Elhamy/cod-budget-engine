from __future__ import annotations

import uuid
from typing import Any

from sqlmodel import Session, select

from backend.app.models import Recommendation, RecommendationStatus, Store, StoreDataSnapshot
from backend.app.services.state_builder import build_store_state


def store_dashboard(session: Session, store: Store) -> dict[str, Any]:
    state = build_store_state(session, store)
    snap = session.exec(
        select(StoreDataSnapshot).where(StoreDataSnapshot.store_id == store.id)
    ).first()
    payload = snap.payload if snap else {}

    orders = payload.get("orders") or []
    shipments = payload.get("shipments") or []
    inventory = payload.get("inventory") or []
    history = state.get("history") or []

    refusal = _refusal_rate(shipments)
    sales_total = sum(float(o.get("total") or 0) for o in orders)
    cash_collected = sum(float(h.get("cash_collected", 0)) for h in history)
    if not orders and history:
        sales_total = sum(float(h.get("revenue") or 0) for h in history)
        if not cash_collected:
            cash_collected = sum(float(h.get("cash_collected", 0)) for h in history)
        if not shipments:
            rates = [float(h.get("refusal_rate") or 0) for h in history]
            if rates:
                refusal = round(sum(rates) / len(rates), 4)

    inv_by_size: dict[str, int] = {}
    for row in inventory:
        key = f"{row.get('product_id')}:{row.get('size')}"
        inv_by_size[key] = inv_by_size.get(key, 0) + int(row.get("quantity") or 0)

    weekly = history

    pending = session.exec(
        select(Recommendation).where(
            Recommendation.store_id == store.id,
            Recommendation.status == RecommendationStatus.pending,
        )
    ).all()

    return {
        "store_id": str(store.id),
        "sales_total": sales_total,
        "refusal_rate": refusal,
        "inventory_by_size": inv_by_size,
        "cash_collected": cash_collected,
        "cash_pending": max(0.0, sales_total - cash_collected),
        "weekly_series": weekly,
        "pending_recommendations": len(pending),
        "attribution_coverage": (state.get("attribution") or {}).get("coverage"),
    }


def _refusal_rate(shipments: list[dict[str, Any]]) -> float:
    if not shipments:
        return 0.0
    refused = sum(1 for s in shipments if s.get("status") == "refused")
    return round(refused / len(shipments), 4)