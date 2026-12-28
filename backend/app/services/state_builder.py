from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Any

from fastapi import HTTPException
from sqlmodel import Session, select

from backend.app.core.config import settings
from backend.app.models import Store, StoreDataSnapshot, StoreStateCache, WeeklyPlan


def _week_start(d: date | None = None) -> str:
    local_date = d or datetime.now(ZoneInfo("Africa/Cairo")).date()
    return (local_date - timedelta(days=local_date.weekday())).isoformat()


def build_store_state(session: Session, store: Store, week: str | None = None) -> dict[str, Any]:
    ws = week or _week_start()
    try:
        plan_week = date.fromisoformat(ws)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="تاريخ الأسبوع يجب أن يكون بصيغة YYYY-MM-DD") from exc
    if plan_week.weekday() != 0:
        raise HTTPException(status_code=400, detail="تاريخ بداية الخطة يجب أن يكون يوم الاثنين.")

    snapshot = session.exec(
        select(StoreDataSnapshot).where(
            StoreDataSnapshot.tenant_id == store.tenant_id,
            StoreDataSnapshot.store_id == store.id,
        )
    ).first()
    if snapshot and snapshot.payload:
        state = _state_from_canonical(store, snapshot.payload, ws)
        state["budget_weekly"] = float(store.weekly_budget or 0)
        return _contract_state(state)

    if settings.ALLOW_DEMO_DATA:
        cache = session.get(StoreStateCache, store.id)
        if cache and cache.state:
            state = _contract_state(dict(cache.state))
            state["store_id"] = str(store.id)
            state["week_start"] = ws
            state["budget_weekly"] = float(store.weekly_budget or state.get("budget_weekly", 0))
            return _contract_state(state)

    raise HTTPException(
        status_code=409,
        detail="لا توجد بيانات متجر فعلية كافية. ارفع بيانات المنتجات والمخزون والإنفاق الإعلاني والطلبات أولاً.",
    )


def _state_from_canonical(store: Store, payload: dict[str, Any], week_start: str) -> dict[str, Any]:
    from connectors.attribution import build_attribution

    if store.currency != "EGP":
        raise HTTPException(status_code=422, detail="المحرك الحالي يتطلب بيانات بالجنيه المصري EGP.")

    attribution = build_attribution(payload)
    plan_week = date.fromisoformat(week_start)
    previous_week_start = plan_week - timedelta(days=7)
    spend_by_ad: dict[str, float] = {}
    for row in payload.get("ad_spend") or []:
        try:
            spend_date = date.fromisoformat(str(row.get("date") or "")[:10])
        except ValueError:
            continue
        if not (previous_week_start <= spend_date < plan_week):
            continue
        ad_set_id = str(row.get("ad_set_id") or row.get("ad_set_name") or "").strip()
        if ad_set_id:
            spend_by_ad[ad_set_id] = spend_by_ad.get(ad_set_id, 0.0) + float(row.get("spend") or 0)

    if not spend_by_ad:
        raise HTTPException(
            status_code=422,
            detail=f"لا توجد بيانات إنفاق إعلاني للفترة من {previous_week_start.isoformat()} إلى {week_start}.",
        )

    ad_sets = [
        {
            "id": ad_set_id,
            "name": ad_set_id,
            "spend_last_week": spend,
            "product_ids": list((attribution.matrix.get(ad_set_id) or {}).keys()),
            "status": "active",
        }
        for ad_set_id, spend in spend_by_ad.items()
    ]

    inventory_by_product: dict[str, dict[str, int]] = {}
    for row in payload.get("inventory") or []:
        product_id = str(row.get("product_id") or "").strip()
        size = str(row.get("size") or "").strip()
        if product_id and size:
            size_map = inventory_by_product.setdefault(product_id, {})
            size_map[size] = size_map.get(size, 0) + int(float(row.get("quantity") or 0))

    products: list[dict[str, Any]] = []
    for product in payload.get("products") or []:
        product_id = str(product.get("id") or product.get("product_id") or "").strip()
        if not product_id:
            continue
        sizes = inventory_by_product.get(product_id, {})
        stock_total = sum(sizes.values())
        size_weights = {
            size: (quantity / stock_total if stock_total else 0.0)
            for size, quantity in sizes.items()
        }
        required = ("price", "unit_cost", "ship_cost", "refusal_cost", "cod_fee_rate", "stale_value")
        missing = [key for key in required if product.get(key) in (None, "")]
        if missing:
            raise HTTPException(
                status_code=422,
                detail=f"بيانات المنتج {product_id} ناقصة: {', '.join(missing)}. لا يمكن توليد خطة بأرقام افتراضية.",
            )
        core_sizes = product.get("core_sizes") or []
        if isinstance(core_sizes, str):
            core_sizes = [value.strip() for value in core_sizes.replace("|", ",").split(",") if value.strip()]
        products.append({
            "id": product_id,
            "name": str(product.get("name") or product.get("product_name") or product_id),
            "category": str(product.get("category") or "general"),
            "price": float(product["price"]),
            "unit_cost": float(product["unit_cost"]),
            "ship_cost": float(product["ship_cost"]),
            "refusal_cost": float(product["refusal_cost"]),
            "cod_fee_rate": float(product["cod_fee_rate"]),
            "discount_options": product.get("discount_options") or [0, 0.1, 0.2, 0.3],
            "sizes": sizes,
            "core_sizes": list(core_sizes),
            "size_weights": size_weights,
            "stale_value": float(product["stale_value"]),
        })

    if not products:
        raise HTTPException(
            status_code=422,
            detail="بيانات المنتجات غير موجودة. ارفع ملف products الذي يحتوي السعر والتكلفة وسياسة المقاسات.",
        )

    return {
        "store_id": str(store.id),
        "week_start": week_start,
        "budget_weekly": float(store.weekly_budget or 0),
        "cash_available": float(payload.get("cash_available") or 0),
        "currency": store.currency,
        "ad_sets": ad_sets,
        "products": products,
        "history": _history_from_payload(payload, attribution.matrix),
        "attribution": {"matrix": attribution.matrix, "coverage": attribution.coverage},
    }


def _contract_state(state: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "store_id", "week_start", "budget_weekly", "cash_available", "currency",
        "ad_sets", "products", "history", "attribution",
    }
    cleaned = {key: state[key] for key in allowed if key in state}
    if isinstance(cleaned.get("attribution"), dict):
        attr = cleaned["attribution"]
        cleaned["attribution"] = {key: attr[key] for key in ("matrix", "coverage") if key in attr}
    return cleaned


def _history_from_payload(
    payload: dict[str, Any],
    attribution_matrix: dict[str, dict[str, float]],
) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str, str], dict[str, Any]] = {}

    def bucket_for(week: str, product_id: str, ad_set_id: str) -> dict[str, Any]:
        key = (week, product_id, ad_set_id)
        return buckets.setdefault(key, {
            "week_start": week,
            "product_id": product_id,
            "ad_set_id": ad_set_id,
            "spend": 0.0,
            "impressions": 0,
            "clicks": 0,
            "orders": 0,
            "delivered": 0,
            "refused": 0,
            "returned": 0,
            "revenue": 0.0,
            "size_sales": {},
        })

    for row in payload.get("ad_spend") or []:
        ad_set_id = str(row.get("ad_set_id") or row.get("ad_set_name") or "").strip()
        week = _week_for(row.get("date"))
        if not ad_set_id or not week:
            continue
        for product_id, weight in (attribution_matrix.get(ad_set_id) or {}).items():
            bucket = bucket_for(week, str(product_id), ad_set_id)
            bucket["spend"] += float(row.get("spend") or 0) * float(weight)
            bucket["impressions"] += int(float(row.get("impressions") or 0) * float(weight))
            bucket["clicks"] += int(float(row.get("clicks") or 0) * float(weight))

    items_by_order: dict[str, list[dict[str, Any]]] = {}
    for item in payload.get("order_items") or []:
        items_by_order.setdefault(str(item.get("order_id")), []).append(item)

    shipment_events: dict[str, list[tuple[str, int, str]]] = {}
    for index, shipment in enumerate(payload.get("shipments") or []):
        order_id = str(shipment.get("order_id") or "").strip()
        if not order_id:
            continue
        stamp = str(
            shipment.get("updated_at")
            or shipment.get("created_at")
            or shipment.get("delivered_at")
            or ""
        )
        shipment_events.setdefault(order_id, []).append(
            (stamp, index, str(shipment.get("status") or "").strip().lower())
        )

    for order in payload.get("orders") or []:
        order_id = str(order.get("id") or order.get("order_id") or "")
        items = items_by_order.get(order_id) or []
        ad_set_id = str(order.get("ad_set_id") or order.get("utm_campaign") or "").strip()
        week = _week_for(order.get("order_date") or order.get("created_at"))
        if not ad_set_id or not week or not items:
            continue

        status_events = shipment_events.get(order_id) or []
        raw_status = (
            max(status_events, key=lambda item: (item[0], item[1]))[2]
            if status_events
            else str(order.get("shipping_status") or order.get("status") or "").strip().lower()
        )
        status = _classify_status(raw_status)

        total_qty = sum(max(1, int(item.get("quantity") or 1)) for item in items)
        product_totals: dict[str, dict[str, Any]] = {}
        for item in items:
            product_id = str(item.get("product_id") or "").strip()
            if not product_id:
                continue
            quantity = max(1, int(item.get("quantity") or 1))
            entry = product_totals.setdefault(product_id, {"quantity": 0, "revenue": 0.0, "sizes": {}})
            entry["quantity"] += quantity
            line_revenue = float(item.get("line_total") or 0)
            if not line_revenue:
                line_revenue = float(order.get("total") or 0) * quantity / max(1, total_qty)
            entry["revenue"] += line_revenue
            size = str(item.get("size") or "unknown")
            entry["sizes"][size] = entry["sizes"].get(size, 0) + quantity

        for product_id, totals in product_totals.items():
            bucket = bucket_for(week, product_id, ad_set_id)
            bucket["orders"] += 1
            if status == "delivered":
                bucket["delivered"] += 1
                bucket["revenue"] += totals["revenue"]
            elif status == "refused":
                bucket["refused"] += 1
            elif status == "returned":
                bucket["returned"] += 1
            for size, quantity in totals["sizes"].items():
                bucket["size_sales"][size] = bucket["size_sales"].get(size, 0) + quantity

    return sorted(
        buckets.values(),
        key=lambda row: (row["week_start"], row["ad_set_id"], row["product_id"]),
    )


def _classify_status(raw: str) -> str | None:
    value = raw.casefold()
    if any(token in value for token in ("return", "مرتج")):
        return "returned"
    if any(token in value for token in ("refus", "رفض")):
        return "refused"
    if ("deliver" in value and "undeliver" not in value) or "fulfilled" in value or "completed" in value or "تم التسليم" in value:
        return "delivered"
    return None


def _week_for(raw_date: Any) -> str | None:
    if not raw_date:
        return None
    try:
        parsed = date.fromisoformat(str(raw_date)[:10])
    except ValueError:
        return None
    return (parsed - timedelta(days=parsed.weekday())).isoformat()


def save_plan(session: Session, store: Store, decision: dict[str, Any]) -> WeeklyPlan:
    plan = WeeklyPlan(
        tenant_id=store.tenant_id,
        store_id=store.id,
        week_start=decision["week_start"],
        decision=decision,
    )
    session.add(plan)
    return plan
