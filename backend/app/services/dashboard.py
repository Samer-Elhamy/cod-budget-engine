from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlmodel import Session, select

from backend.app.models import Recommendation, RecommendationStatus, Store, StoreDataSnapshot
from backend.app.services.state_builder import build_store_state


def store_dashboard(session: Session, store: Store) -> dict[str, Any]:
    snapshot = session.exec(
        select(StoreDataSnapshot).where(
            StoreDataSnapshot.tenant_id == store.tenant_id,
            StoreDataSnapshot.store_id == store.id,
        )
    ).first()
    payload = snapshot.payload if snapshot else {}

    orders = payload.get("orders") or []
    shipments = payload.get("shipments") or []
    inventory = payload.get("inventory") or []
    order_by_id = {
        str(order.get("id") or order.get("order_id")): order
        for order in orders if order.get("id") or order.get("order_id")
    }

    delivered_ids: set[str] = set()
    refused_ids: set[str] = set()
    returned_ids: set[str] = set()
    for shipment in shipments:
        order_id = str(shipment.get("order_id") or "")
        status = str(shipment.get("status") or "").strip().lower()
        if not order_id:
            continue
        if "return" in status or "مرتج" in status:
            returned_ids.add(order_id)
        elif "refus" in status or "رفض" in status:
            refused_ids.add(order_id)
        elif "deliver" in status and "undeliver" not in status:
            delivered_ids.add(order_id)

    sales_total = sum(float(order.get("total") or 0) for order in orders)
    cash_values = [
        float(order_by_id[order_id]["cash_collected"])
        for order_id in delivered_ids
        if order_id in order_by_id and order_by_id[order_id].get("cash_collected") not in (None, "")
    ]
    cash_is_complete = bool(delivered_ids) and len(cash_values) == len(delivered_ids)
    cash_collected = sum(cash_values) if cash_is_complete else None

    inventory_by_size: dict[str, int] = {}
    for row in inventory:
        key = f"{row.get('product_id')}:{row.get('size')}"
        inventory_by_size[key] = inventory_by_size.get(key, 0) + int(float(row.get("quantity") or 0))

    pending = session.exec(
        select(Recommendation).where(
            Recommendation.tenant_id == store.tenant_id,
            Recommendation.store_id == store.id,
            Recommendation.status == RecommendationStatus.pending,
        )
    ).all()
    known_status_ids = delivered_ids | refused_ids | returned_ids
    refusal_rate = len(refused_ids) / len(known_status_ids) if known_status_ids else None

    try:
        state = build_store_state(session, store)
        history = state.get("history") or []
        attribution_coverage = (state.get("attribution") or {}).get("coverage")
    except HTTPException:
        history = []
        attribution_coverage = None

    unresolved_ids = set(order_by_id) - known_status_ids
    unresolved_value = sum(float(order_by_id[oid].get("total") or 0) for oid in unresolved_ids)
    return {
        "store_id": str(store.id),
        "has_ingested_data": bool(payload),
        "sales_total": round(sales_total, 2),
        "refusal_rate": round(refusal_rate, 4) if refusal_rate is not None else None,
        "inventory_by_size": inventory_by_size,
        "cash_collected": round(cash_collected, 2) if cash_collected is not None else None,
        "cash_pending": round(unresolved_value, 2) if order_by_id else None,
        "cash_available": payload.get("cash_available"),
        "weekly_series": history,
        "pending_recommendations": len(pending),
        "attribution_coverage": attribution_coverage,
        "shipment_status_coverage": len(known_status_ids) / len(order_by_id) if order_by_id else 0.0,
    }
