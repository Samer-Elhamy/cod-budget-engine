"""Rolling-horizon MPC (plan H weeks, apply first)."""

from __future__ import annotations

import copy
from datetime import date, timedelta
from typing import Any

from core.estimate import estimate_products, estimates_dict
from core.milp import plan_milp
from core.profit_model import (
    SIZE_STOCKOUT_PENALTY,
    core_stockout_factor,
    expected_weekly_orders,
    unit_margin,
)


def plan_mpc(
    state: dict[str, Any],
    constraints: dict[str, Any] | None = None,
    horizon_weeks: int = 4,
) -> dict[str, Any]:
    """Roll MILP *horizon_weeks* forward on a copied state; return first-week decision."""
    rolling = copy.deepcopy(state)
    decisions: list[dict[str, Any]] = []
    cons = dict(constraints or {})

    for h in range(horizon_weeks):
        dec = plan_milp(rolling, cons)
        decisions.append(dec)
        if h == horizon_weeks - 1:
            break
        _advance_state(rolling, dec)

    return decisions[0]


def _advance_state(state: dict[str, Any], decision: dict[str, Any]) -> None:
    """One-week roll using model expectations (inner MPC loop, not simulator truth)."""
    spend_by_g = {a["ad_set_id"]: a["budget"] for a in decision.get("allocations", [])}
    matrix = state["attribution"]["matrix"]
    products = {p["id"]: p for p in state["products"]}

    product_spend: dict[str, float] = {pid: 0.0 for pid in products}
    for g_id, amt in spend_by_g.items():
        row = matrix.get(g_id, {})
        if row:
            total = sum(row.values()) or 1.0
            for pid, sh in row.items():
                product_spend[pid] = product_spend.get(pid, 0.0) + amt * (sh / total)
        else:
            ids = next((g["product_ids"] for g in state["ad_sets"] if g["id"] == g_id), [])
            if ids:
                share = amt / len(ids)
                for pid in ids:
                    product_spend[pid] = product_spend.get(pid, 0.0) + share

    disc_by_pid = {d["product_id"]: float(d["discount"]) for d in decision.get("discounts", [])}
    posteriors = estimates_dict(estimate_products(state))
    week_start = state["week_start"]

    for g in state["ad_sets"]:
        g["spend_last_week"] = spend_by_g.get(g["id"], g.get("spend_last_week", 0.0))

    history = list(state.get("history", []))
    for pid, meta in products.items():
        par = posteriors.get(pid, {})
        sf = core_stockout_factor(
            meta["sizes"], meta.get("core_sizes", []), SIZE_STOCKOUT_PENALTY
        )
        disc = disc_by_pid.get(pid, 0.0)
        xs = product_spend.get(pid, 0.0)
        orders = int(round(expected_weekly_orders(xs, par, disc, sf)))
        margin_u = unit_margin(xs, meta, par, disc)
        delivered = max(int(round(orders * (1.0 - float(par.get("r0", 0.12))))), 0)
        refused = max(orders - delivered, 0)
        revenue = delivered * meta["price"] * (1.0 - disc)

        # Deplete inventory along core size preference order.
        sizes = list(meta.get("size_weights", meta["sizes"]).keys()) or list(meta["sizes"].keys())
        remaining = orders
        for sz in sizes:
            if remaining <= 0:
                break
            take = min(meta["sizes"].get(sz, 0), remaining)
            meta["sizes"][sz] = max(meta["sizes"].get(sz, 0) - take, 0)
            remaining -= take

        g_id = next(
            (g["id"] for g in state["ad_sets"] if pid in g.get("product_ids", [])),
            state["ad_sets"][0]["id"],
        )
        history.append(
            {
                "week_start": week_start,
                "product_id": pid,
                "ad_set_id": g_id,
                "spend": round(xs, 2),
                "impressions": int(xs / 0.045 * 1000) if xs > 0 else 0,
                "clicks": 0,
                "orders": orders,
                "delivered": delivered,
                "refused": refused,
                "returned": 0,
                "revenue": round(revenue, 2),
                "size_sales": {},
            }
        )

    state["history"] = history

    try:
        d0 = date.fromisoformat(week_start)
        state["week_start"] = (d0 + timedelta(days=7)).isoformat()
    except ValueError:
        pass

    cash_in = float(decision.get("expected", {}).get("cash_collected", 0.0))
    state["cash_available"] = float(state["cash_available"]) + cash_in - sum(spend_by_g.values())