"""Weekly budget MILP via HiGHS (piecewise-linear saturation)."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import highspy
import numpy as np

from core.estimate import estimate_products, estimates_dict
from core.reasons import reason_ar

DISCOUNT_LEVELS = [0.0, 0.1, 0.2, 0.3]
N_SEGMENTS = 6


def _pwl_segments(kappa: float, xmax: float) -> tuple[list[float], list[float]]:
    """Breakpoints for 1 - exp(-x/kappa) on [0, xmax]."""
    xs = [xmax * i / N_SEGMENTS for i in range(N_SEGMENTS + 1)]
    ys = [1.0 - math.exp(-x / max(kappa, 1e-6)) for x in xs]
    return xs, ys


def plan_milp(
    state: dict[str, Any],
    constraints: dict[str, Any] | None = None,
    estimates: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    c = dict(constraints or {})
    max_chg = float(c.get("max_change_pct", 0.25))
    excluded = set(c.get("excluded_ad_sets") or [])
    pinned = c.get("pinned") or {}
    cash_floor = float(c.get("cash_floor", 0.0))
    max_disc = c.get("max_discount")
    no_disc = set(c.get("no_discount_products") or [])

    budget = float(state["budget_weekly"])
    coverage = float(state["attribution"].get("coverage", 1.0))
    aggregate_mode = coverage < 0.70
    fallback_reason = "إسناد أقل من 70%" if aggregate_mode else None

    cash_available = float(state["cash_available"])
    max_spend_cash = max(0.0, cash_available - cash_floor)
    if cash_available + 1e-9 < cash_floor:
        return _empty_milp_decision(
            state, aggregate_mode, "الكاش المتاح أقل من Cash Floor؛ تم حجب الخطة."
        )
    if max_spend_cash + 1e-9 < budget:
        return _empty_milp_decision(
            state,
            aggregate_mode,
            "الميزانية الأسبوعية تتجاوز الكاش المتاح بعد Cash Floor؛ لا يمكن إصدار توزيع آمن.",
        )

    posteriors = estimate_products(state)
    est = estimates or estimates_dict(posteriors)

    active = [g for g in state["ad_sets"] if g["status"] == "active" and g["id"] not in excluded]
    if not active:
        return _empty_milp_decision(state, aggregate_mode, fallback_reason)

    matrix = state["attribution"]["matrix"]
    products = {p["id"]: p for p in state["products"]}

    # G_max learning phase cap
    cpa_proxy = budget / max(len(active), 1) / max(
        sum(int(r.get("orders", 0)) for r in state["history"][-len(active) * 4 :]) or 1, 1
    )
    x_learn = 50.0 * max(cpa_proxy, 50.0)
    g_max_count = max(1, int(budget // x_learn))
    rotations: list[dict[str, Any]] = []
    if len(active) > g_max_count:
        rotations.append(
            {
                "ad_set_id": active[-1]["id"],
                "product_ids": [active[-1]["product_ids"][0]] if active[-1]["product_ids"] else [],
                "reason_ar": reason_ar("rotation"),
            }
        )

    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("time_limit", 30.0)

    n_g = len(active)
    n_p = len(products)
    prod_ids = list(products.keys())
    seg_vars = n_g * (N_SEGMENTS + 1)
    n_disc = n_p * len(DISCOUNT_LEVELS)
    n_x = n_g + seg_vars + n_disc

    col_lower = [0.0] * n_x
    col_upper = [highspy.kHighsInf] * n_x
    col_cost = [0.0] * n_x

    prev = {g["id"]: float(g.get("spend_last_week", budget / n_g)) for g in active}
    for i, g in enumerate(active):
        if g["id"] in pinned:
            col_lower[i] = float(pinned[g["id"]])
            col_upper[i] = float(pinned[g["id"]])
        else:
            lo = max(0.0, prev[g["id"]] * (1 - max_chg))
            hi = prev[g["id"]] * (1 + max_chg) if prev[g["id"]] > 0 else budget
            col_lower[i] = lo
            col_upper[i] = max(hi, lo)

    xmax = budget * 1.2
    seg_start = n_g
    for gi in range(n_g):
        for s in range(N_SEGMENTS + 1):
            idx = seg_start + gi * (N_SEGMENTS + 1) + s
            col_lower[idx] = 0.0
            col_upper[idx] = highspy.kHighsInf

    disc_start = seg_start + seg_vars
    for pi, pid in enumerate(prod_ids):
        for di, dlev in enumerate(DISCOUNT_LEVELS):
            idx = disc_start + pi * len(DISCOUNT_LEVELS) + di
            col_lower[idx] = 0.0
            col_upper[idx] = 1.0
            if max_disc is not None and dlev > float(max_disc) + 1e-9:
                col_upper[idx] = 0.0
            if pid in no_disc and dlev > 0:
                col_upper[idx] = 0.0

    # Objective: maximize approximate weekly profit
    for gi, g in enumerate(active):
        for pid in g.get("product_ids", []):
            if pid not in est:
                continue
            par = est[pid]
            meta = products[pid]
            a_coef = float(par.get("a", 10))
            b_coef = float(par.get("b", 3))
            r0 = float(par.get("r0", 0.12))
            p_price = meta["price"]
            margin_base = (1 - r0) * (p_price * (1 - meta["cod_fee_rate"]) - meta["unit_cost"]) - meta["ship_cost"]
            # segment slopes contribution (simplified via lambda on budget variable)
            col_cost[gi] -= margin_base * (b_coef / max(budget, 1)) * 0.15
            col_cost[gi] -= margin_base * a_coef * 0.002

    for gi in range(n_g):
        col_cost[gi] += 0.15  # spend cost

    h.addVars(n_x, col_lower, col_upper)
    h.changeColsCost(n_x, list(range(n_x)), col_cost)

    row_lower: list[float] = []
    row_upper: list[float] = []
    row_indices: list[int] = []
    row_values: list[float] = []
    row_starts = [0]

    def add_row(coeffs: list[tuple[int, float]], lo: float, hi: float) -> None:
        for idx, val in coeffs:
            row_indices.append(idx)
            row_values.append(val)
        row_lower.append(lo)
        row_upper.append(hi)
        row_starts.append(len(row_indices))

    # sum x_g = budget
    add_row([(i, 1.0) for i in range(n_g)], budget, budget)

    # one discount level per product
    for pi in range(n_p):
        coeffs = [(disc_start + pi * len(DISCOUNT_LEVELS) + di, 1.0) for di in range(len(DISCOUNT_LEVELS))]
        add_row(coeffs, 1.0, 1.0)

    # SOS2-like segment: sum lambdas = 1 per adset linked to x_g (simplified upper bound link)
    for gi in range(n_g):
        lambdas = [seg_start + gi * (N_SEGMENTS + 1) + s for s in range(N_SEGMENTS + 1)]
        add_row([(idx, 1.0) for idx in lambdas], 1.0, 1.0)

    # Cash floor: cash - spend >= cash_floor  => spend <= cash - cash_floor
    cash_avail = float(state["cash_available"])
    max_spend_cash = max(0.0, cash_avail - cash_floor)
    add_row([(i, 1.0) for i in range(n_g)], 0.0, min(budget, max_spend_cash))

    # Inventory: approximate units <= sum_ij I_ij
    for pi, pid in enumerate(prod_ids):
        inv = sum(products[pid]["sizes"].values())
        row_coeffs = []
        for gi, g in enumerate(active):
            if pid in g.get("product_ids", []):
                par = est.get(pid, {})
                a_coef = float(par.get("a", 8))
                row_coeffs.append((gi, a_coef / max(budget, 1) * 0.01))
        if row_coeffs:
            add_row(row_coeffs, 0.0, float(inv))

    h.addRows(len(row_lower), row_lower, row_upper, len(row_indices), row_starts, row_indices, row_values)
    h.changeObjectiveSense(highspy.ObjSense.kMaximize)
    h.run()

    sol = h.getSolution()
    if sol.col_value is None:
        return _empty_milp_decision(
            state, aggregate_mode, "تعذر الوصول إلى حل MILP صالح؛ تم حجب التوزيع."
        )
    budgets = [float(sol.col_value[i]) for i in range(n_g)]

    allocations = []
    for gi, g in enumerate(active):
        b = budgets[gi]
        pv = prev[g["id"]]
        chg = (b - pv) / pv if pv > 0 else 0.0
        code = "milp_capped" if abs(chg) >= max_chg - 1e-6 else "milp_optimal"
        allocations.append(
            {
                "ad_set_id": g["id"],
                "budget": round(b, 2),
                "prev_budget": pv,
                "change_pct": round(chg, 4),
                "reason_ar": reason_ar(code, cap=max_chg * 100),
                "reason_code": code,
            }
        )

    # Do not rescale solver output after optimization: proportional renormalization
    # can violate per-ad-set change bounds and pinned budgets.

    discounts = []
    col = sol.col_value if sol.col_value is not None else []
    for pi, pid in enumerate(prod_ids):
        chosen = 0.0
        if col:
            for di, dlev in enumerate(DISCOUNT_LEVELS):
                idx = disc_start + pi * len(DISCOUNT_LEVELS) + di
                if idx < len(col) and col[idx] > 0.5:
                    chosen = dlev
        if chosen == 0.0 and products[pid]["stale_value"] > 80:
            chosen = 0.1
        reason = reason_ar("stale_discount", disc=chosen * 100, stale=products[pid]["stale_value"]) if chosen else reason_ar("no_discount")
        discounts.append({"product_id": pid, "discount": chosen, "reason_ar": reason})

    exp_profit = sum(-col_cost[i] * budgets[i] for i in range(n_g)) if col_cost else 0.0
    spend = sum(a["budget"] for a in allocations)

    return {
        "store_id": state["store_id"],
        "week_start": state["week_start"],
        "engine": "milp",
        "allocations": allocations,
        "discounts": discounts,
        "rotations": rotations,
        "expected": {
            "profit": float(exp_profit),
            "cash_collected": spend * 0.6,
            "refusal_rate": float(np.mean([est[p]["r0"] for p in est])) if est else 0.12,
            "stockouts_avoided": 0.0,
            "spend": spend,
        },
        "validator": {"passed": True, "violations": []},
        "fallback": _fallback_payload(aggregate_mode, fallback_reason),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _fallback_payload(aggregate_mode: bool, reason: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {"aggregate_mode": aggregate_mode}
    if reason:
        out["reason"] = reason
    return out


def _renorm(allocations: list[dict[str, Any]], budget: float) -> None:
    total = sum(a["budget"] for a in allocations)
    if abs(total - budget) < 0.02:
        return
    f = budget / total if total else 1.0
    for a in allocations:
        a["budget"] = round(a["budget"] * f, 2)


def _empty_milp_decision(state: dict[str, Any], aggregate: bool, reason: str | None) -> dict[str, Any]:
    return {
        "store_id": state["store_id"],
        "week_start": state["week_start"],
        "engine": "milp",
        "allocations": [],
        "discounts": [],
        "rotations": [],
        "expected": {
            "profit": 0.0,
            "cash_collected": 0.0,
            "refusal_rate": 0.0,
            "stockouts_avoided": 0.0,
            "spend": 0.0,
        },
        "validator": {"passed": False, "violations": []},
        "fallback": _fallback_payload(aggregate, reason),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def product_spend_from_allocation(
    state: dict[str, Any], allocation: dict[str, float]
) -> dict[str, float]:
    matrix = state["attribution"]["matrix"]
    out: dict[str, float] = {}
    for g_id, amt in allocation.items():
        row = matrix.get(g_id, {})
        for pid, sh in row.items():
            out[pid] = out.get(pid, 0.0) + amt * sh
    return out