"""Rolling-horizon MPC (plan H weeks, apply first)."""

from __future__ import annotations

import copy
from typing import Any

from core.milp import plan_milp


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

    first = decisions[0]
    first["expected"] = dict(first.get("expected", {}))
    first["expected"]["mpc_horizon"] = horizon_weeks  # extra field stripped before schema? 
    first["expected"].pop("mpc_horizon", None)
    return first


def _advance_state(state: dict[str, Any], decision: dict[str, Any]) -> None:
    """Lightweight one-week roll for MPC inner loop."""
    spend_by_g = {a["ad_set_id"]: a["budget"] for a in decision.get("allocations", [])}
    for g in state["ad_sets"]:
        g["spend_last_week"] = spend_by_g.get(g["id"], g.get("spend_last_week", 0.0))
    for d in decision.get("discounts", []):
        for p in state["products"]:
            if p["id"] == d["product_id"]:
                p["discount_applied"] = d["discount"]
    state["cash_available"] = float(state["cash_available"]) + float(
        decision.get("expected", {}).get("cash_collected", 0)
    ) - sum(spend_by_g.values())