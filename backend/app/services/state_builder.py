from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlmodel import Session, select

from backend.app.core.integrations import demo_store
from backend.app.models import Store, StoreDataSnapshot, StoreStateCache, WeeklyPlan


def _week_start(d: date | None = None) -> str:
    d = d or date.today()
    monday = d - timedelta(days=d.weekday())
    return monday.isoformat()


def build_store_state(session: Session, store: Store, week: str | None = None) -> dict[str, Any]:
    ws = week or _week_start()
    cached = session.get(StoreStateCache, store.id)
    if cached and cached.state:
        state = _contract_state(dict(cached.state))
        state["store_id"] = str(store.id)
        state["week_start"] = ws
        state["budget_weekly"] = store.weekly_budget or state.get("budget_weekly", 0)
        return _contract_state(state)

    snap = session.exec(
        select(StoreDataSnapshot).where(StoreDataSnapshot.store_id == store.id)
    ).first()
    if snap and snap.payload:
        state = _state_from_canonical(store, snap.payload, ws)
    else:
        state = demo_store(seed=42, weeks=12)
        state["store_id"] = str(store.id)
        state["week_start"] = ws
    state["budget_weekly"] = float(store.weekly_budget or state.get("budget_weekly", 0))
    return _contract_state(state)


def _state_from_canonical(store: Store, payload: dict[str, Any], week_start: str) -> dict[str, Any]:
    from connectors.attribution import build_attribution

    attribution = build_attribution(payload)
    ad_sets = []
    spend_by_ad: dict[str, float] = {}
    for row in payload.get("ad_spend") or []:
        aid = str(row.get("ad_set_id") or row.get("ad_set_name"))
        spend_by_ad[aid] = spend_by_ad.get(aid, 0.0) + float(row.get("spend") or 0)

    products = {p["id"]: p for p in payload.get("products") or []}
    for aid, spend in spend_by_ad.items():
        product_ids = list(attribution.matrix.get(aid, {}).keys())
        ad_sets.append(
            {
                "id": aid,
                "name": aid,
                "spend_last_week": spend,
                "product_ids": product_ids or list(products.keys())[:1],
                "status": "active",
            }
        )

    product_rows = []
    inv = payload.get("inventory") or []
    seen: set[str] = set()
    for row in inv:
        pid = str(row["product_id"])
        if pid in seen:
            continue
        seen.add(pid)
        product_rows.append(
            {
                "id": pid,
                "name": row.get("product_name") or pid,
                "category": "general",
                "price": float(row.get("price") or 300),
                "unit_cost": float(row.get("unit_cost") or 100),
                "ship_cost": 45.0,
                "refusal_cost": 50.0,
                "cod_fee_rate": 0.03,
                "discount_options": [0, 0.1, 0.2],
                "sizes": ["M", "L"],
                "core_sizes": ["M"],
                "size_weights": {"M": 0.5, "L": 0.5},
                "stale_value": 30.0,
            }
        )

    history = _history_from_payload(payload)
    return {
        "store_id": str(store.id),
        "week_start": week_start,
        "budget_weekly": float(store.weekly_budget or 8000),
        "cash_available": float(payload.get("cash_available") or 20000),
        "currency": "EGP",
        "ad_sets": ad_sets or demo_store()["ad_sets"],
        "products": product_rows or demo_store()["products"],
        "history": history,
        "attribution": {
            "matrix": attribution.matrix,
            "coverage": attribution.coverage,
        },
    }


def _contract_state(state: dict[str, Any]) -> dict[str, Any]:
    allowed_top = {
        "store_id",
        "week_start",
        "budget_weekly",
        "cash_available",
        "currency",
        "ad_sets",
        "products",
        "history",
        "attribution",
    }
    cleaned = {k: state[k] for k in allowed_top if k in state}
    attr = cleaned.get("attribution")
    if isinstance(attr, dict):
        cleaned["attribution"] = {
            k: attr[k] for k in ("matrix", "coverage") if k in attr
        }
    return cleaned


def _history_from_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    orders = payload.get("orders") or []
    if not orders:
        return demo_store()["history"]
    by_week: dict[str, dict[str, float]] = {}
    for o in orders:
        ws = str(o.get("week_start") or o.get("order_date", ""))[:10]
        bucket = by_week.setdefault(ws, {"spend": 0, "revenue": 0, "orders": 0, "refusal_rate": 0.18, "cash_collected": 0})
        bucket["orders"] += 1
        bucket["revenue"] += float(o.get("total") or 0)
    return [
        {"week_start": k, **v}
        for k, v in sorted(by_week.items())
    ]


def save_plan(
    session: Session,
    store: Store,
    decision: dict[str, Any],
) -> WeeklyPlan:
    plan = WeeklyPlan(
        tenant_id=store.tenant_id,
        store_id=store.id,
        week_start=decision["week_start"],
        decision=decision,
    )
    session.add(plan)
    return plan