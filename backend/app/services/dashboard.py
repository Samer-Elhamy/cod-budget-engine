from __future__ import annotations

from typing import Any

from sqlmodel import Session, select

from backend.app.models import Recommendation, RecommendationStatus, Store, StoreDataSnapshot


def _status(raw: Any) -> str | None:
    value = str(raw or "").strip().casefold()
    if any(token in value for token in ("return", "مرتج")):
        return "returned"
    if any(token in value for token in ("refus", "رفض")):
        return "refused"
    if ("deliver" in value and "undeliver" not in value) or "fulfilled" in value or "completed" in value or "تم التسليم" in value:
        return "delivered"
    return None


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

    orders_by_id = {
        str(order.get("id") or order.get("order_id")): order
        for order in orders
        if order.get("id") or order.get("order_id")
    }
    events: dict[str, list[tuple[str, int, str | None]]] = {}
    for index, shipment in enumerate(shipments):
        order_id = str(shipment.get("order_id") or "").strip()
        if order_id:
            stamp = str(
                shipment.get("updated_at")
                or shipment.get("created_at")
                or shipment.get("delivered_at")
                or ""
            )
            events.setdefault(order_id, []).append((stamp, index, _status(shipment.get("status"))))

    status_by_order: dict[str, str | None] = {}
    for order_id, order in orders_by_id.items():
        rows = events.get(order_id) or []
        status_by_order[order_id] = (
            max(rows, key=lambda item: (item[0], item[1]))[2]
            if rows
            else _status(order.get("shipping_status") or order.get("status"))
        )

    delivered_ids = {oid for oid, value in status_by_order.items() if value == "delivered"}
    refused_ids = {oid for oid, value in status_by_order.items() if value == "refused"}
    returned_ids = {oid for oid, value in status_by_order.items() if value == "returned"}
    known_ids = delivered_ids | refused_ids | returned_ids

    gross_order_value = sum(float(order.get("total") or 0) for order in orders_by_id.values())
    delivered_sales = sum(float(orders_by_id[oid].get("total") or 0) for oid in delivered_ids)
    cash_values = [
        float(orders_by_id[oid]["cash_collected"])
        for oid in delivered_ids
        if orders_by_id[oid].get("cash_collected") not in (None, "")
    ]
    cash_complete = bool(delivered_ids) and len(cash_values) == len(delivered_ids)
    cash_collected = sum(cash_values) if cash_complete else None

    pending_ids = set(orders_by_id) - known_ids
    cash_pending = (
        sum(float(orders_by_id[oid].get("total") or 0) for oid in pending_ids)
        if orders_by_id
        else None
    )
    refusal_denominator = len(known_ids)
    refusal_rate = len(refused_ids) / refusal_denominator if refusal_denominator else None

    inventory_by_size: dict[str, dict[str, int]] = {}
    for row in inventory:
        product_id = str(row.get("product_id") or "").strip()
        size = str(row.get("size") or "").strip()
        if product_id and size:
            sizes = inventory_by_size.setdefault(product_id, {})
            sizes[size] = sizes.get(size, 0) + int(float(row.get("quantity") or 0))

    history = payload.get("history") or []
    if not history and payload:
        from connectors.attribution import build_attribution
        from backend.app.services.state_builder import _history_from_payload

        attribution = build_attribution(payload)
        history = _history_from_payload(payload, attribution.matrix)
    weekly_map: dict[str, dict[str, Any]] = {}
    for row in history:
        week = str(row.get("week_start") or "")
        if not week:
            continue
        item = weekly_map.setdefault(week, {
            "week_start": week,
            "sales": 0.0,
            "ad_spend": 0.0,
            "profit": None,
            "delivered": 0,
            "refused": 0,
            "returned": 0,
        })
        item["sales"] += float(row.get("revenue") or 0)
        item["ad_spend"] += float(row.get("spend") or 0)
        item["delivered"] += int(row.get("delivered") or 0)
        item["refused"] += int(row.get("refused") or 0)
        item["returned"] += int(row.get("returned") or 0)
    weekly = []
    for week in sorted(weekly_map):
        row = weekly_map[week]
        denominator = row["delivered"] + row["refused"] + row["returned"]
        row["refusal_rate"] = row["refused"] / denominator if denominator else None
        row.pop("delivered")
        row.pop("refused")
        row.pop("returned")
        weekly.append(row)

    pending_recommendations = session.exec(
        select(Recommendation).where(
            Recommendation.tenant_id == store.tenant_id,
            Recommendation.store_id == store.id,
            Recommendation.status == RecommendationStatus.pending,
        )
    ).all()

    result = {
        "store_id": str(store.id),
        "has_ingested_data": bool(payload),
        "sales": round(delivered_sales, 2) if len(known_ids) == len(orders_by_id) and orders_by_id else None,
        "sales_total": round(gross_order_value, 2),
        "refusal_rate": round(refusal_rate, 4) if refusal_rate is not None else None,
        "inventory_by_size": inventory_by_size,
        "cash": {
            "collected": round(cash_collected, 2) if cash_collected is not None else None,
            "pending": round(cash_pending, 2) if cash_pending is not None else None,
        },
        "cash_collected": round(cash_collected, 2) if cash_collected is not None else None,
        "cash_pending": round(cash_pending, 2) if cash_pending is not None else None,
        "cash_available": payload.get("cash_available"),
        "weekly": weekly,
        "weekly_series": history,
        "pending_recommendations": len(pending_recommendations),
        "shipment_status_coverage": len(known_ids) / len(orders_by_id) if orders_by_id else 0.0,
    }
    return result
