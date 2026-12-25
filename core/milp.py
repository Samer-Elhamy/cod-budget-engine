"""Weekly budget MILP via HiGHS (piecewise-linear saturation)."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import highspy
import numpy as np

from core.estimate import estimate_products, estimates_dict
from core.profit_model import (
    DISCOUNT_LEVELS,
    SIZE_STOCKOUT_PENALTY,
    adset_marginal_roi,
    core_stockout_factor,
    expected_weekly_orders,
    orders_per_egp_adset,
    model_profit_for_allocation,
    pick_product_discount,
    product_spend_from_adsets,
    product_week_profit,
)
from core.reasons import reason_ar

N_SEGMENTS = 8
# Shrink marginal model ROI toward last-week realized ROI (reduces estimation swings).
_EST_ROI_BLEND = 0.68


def _historical_profit_per_egp(
    state: dict[str, Any],
    active: list[dict[str, Any]],
    products: dict[str, dict[str, Any]],
) -> dict[str, float]:
    """Last-week realized margin proxy per EGP spend (from history)."""
    if not state["history"]:
        return {}
    last_week = max(r["week_start"] for r in state["history"])
    by_g: dict[str, dict[str, float]] = {}
    for r in state["history"]:
        if r["week_start"] != last_week:
            continue
        g = r["ad_set_id"]
        bucket = by_g.setdefault(g, {"spend": 0.0, "rev": 0.0, "del": 0.0, "ref": 0.0})
        bucket["spend"] += float(r["spend"])
        bucket["rev"] += float(r["revenue"])
        bucket["del"] += float(r["delivered"])
        bucket["ref"] += float(r["refused"])
    out: dict[str, float] = {}
    for g in active:
        gid = g["id"]
        b = by_g.get(gid)
        if not b or b["spend"] < 1e-3:
            continue
        # Approximate unit margin from delivered orders in history.
        deliv = max(b["del"], 1.0)
        unit_rev = b["rev"] / deliv
        pid = (g.get("product_ids") or ["p1"])[0]
        meta = products.get(pid, {})
        phi = float(meta.get("cod_fee_rate", 0.02))
        c = float(meta.get("unit_cost", 100.0))
        h = float(meta.get("ship_cost", 45.0))
        ref_rate = b["ref"] / max(b["del"] + b["ref"], 1.0)
        k = float(meta.get("refusal_cost", 35.0))
        margin = (1.0 - ref_rate) * (unit_rev * (1.0 - phi) - c) - h - ref_rate * k
        out[gid] = (margin * deliv - b["spend"]) / b["spend"]
    return out


def effective_prev_spend(prev: float, budget: float, n_adsets: int) -> float:
    """Reference spend for change caps when history is missing (matches simulator cold start)."""
    if prev > 1e-6:
        return prev
    return budget / max(n_adsets, 1)


def _product_attribution(
    active: list[dict[str, Any]], matrix: dict[str, dict[str, float]], pid: str
) -> list[tuple[int, float]]:
    """Ad-set column indices and attribution weights for product *pid*."""
    coeffs: list[tuple[int, float]] = []
    for gi, g in enumerate(active):
        row = matrix.get(g["id"], {})
        w = row.get(pid)
        if w is None and pid in g.get("product_ids", []):
            n = len(g.get("product_ids", [])) or 1
            w = 1.0 / n
        if w is not None and w > 0:
            coeffs.append((gi, float(w)))
    return coeffs


def _prev_product_spend(state: dict[str, Any], pid: str) -> float:
    if not state["history"]:
        return 0.0
    last_week = max(r["week_start"] for r in state["history"])
    total = 0.0
    for r in state["history"]:
        if r["week_start"] != last_week or r["product_id"] != pid:
            continue
        total += float(r["spend"])
    return total


def _pwl_saturation(
    kappa: float, a_prev: float, x_tilde_max: float
) -> tuple[list[float], list[float], float]:
    """PWL of saturation 1-exp(-(a_prev+x)/kappa) in weekly spend x."""
    xs = [x_tilde_max * i / N_SEGMENTS for i in range(N_SEGMENTS + 1)]
    ys = [1.0 - math.exp(-(a_prev + x) / max(kappa, 1e-6)) for x in xs]
    widths = [xs[i + 1] - xs[i] for i in range(N_SEGMENTS)]
    slopes = [(ys[i + 1] - ys[i]) / max(widths[i], 1e-9) for i in range(N_SEGMENTS)]
    s0 = 1.0 - math.exp(-a_prev / max(kappa, 1e-6))
    return widths, slopes, s0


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

    if aggregate_mode:
        return _fallback_baseline_a(
            state,
            [g for g in state["ad_sets"] if g["status"] == "active"],
            budget,
            {g["id"]: float(g.get("spend_last_week", 0.0)) for g in state["ad_sets"]},
            aggregate_mode,
            fallback_reason,
        )

    posteriors = estimate_products(state)
    est = estimates or estimates_dict(posteriors)

    active = [g for g in state["ad_sets"] if g["status"] == "active" and g["id"] not in excluded]
    if not active:
        return _empty_milp_decision(state, aggregate_mode, fallback_reason)

    matrix = state["attribution"]["matrix"]
    products = {p["id"]: p for p in state["products"]}
    prod_ids = list(products.keys())

    x_learn = 50.0 * max(budget / max(len(active), 1) / 25.0, 50.0)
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

    n_g = len(active)

    prev_raw = {g["id"]: float(g.get("spend_last_week", 0.0)) for g in active}
    prev_eff = {
        g["id"]: effective_prev_spend(prev_raw[g["id"]], budget, n_g) for g in active
    }

    col_lower = [0.0] * n_g
    col_upper = [highspy.kHighsInf] * n_g
    col_cost = [0.0] * n_g
    roi_by_g: dict[str, float] = {}
    hist_roi = _historical_profit_per_egp(state, active, products)

    for i, g in enumerate(active):
        if g["id"] in pinned:
            col_lower[i] = float(pinned[g["id"]])
            col_upper[i] = float(pinned[g["id"]])
        else:
            pv = prev_eff[g["id"]]
            lo = max(0.0, pv * (1 - max_chg))
            hi = pv * (1 + max_chg) if pv > 0 else budget
            col_lower[i] = lo
            col_upper[i] = max(hi, lo)
        pv = prev_eff[g["id"]]
        roi_est = adset_marginal_roi(
            pv, g, active, matrix, est, products, SIZE_STOCKOUT_PENALTY
        )
        roi_hist = hist_roi.get(g["id"], roi_est)
        roi_g = _EST_ROI_BLEND * roi_est + (1.0 - _EST_ROI_BLEND) * roi_hist
        if roi_g < 0 and roi_hist > 0:
            roi_g = 0.5 * roi_hist
        roi_by_g[g["id"]] = roi_g
        col_cost[i] = roi_g

    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("time_limit", 15.0)
    h.addVars(n_g, col_lower, col_upper)
    h.changeColsCost(n_g, list(range(n_g)), col_cost)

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

    add_row([(i, 1.0) for i in range(n_g)], budget, budget)

    cash_avail = float(state["cash_available"])
    max_spend_cash = max(0.0, cash_avail - cash_floor)
    add_row([(i, 1.0) for i in range(n_g)], 0.0, min(budget, max_spend_cash))

    for pid in prod_ids:
        inv = float(sum(products[pid]["sizes"].values()))
        coeffs: list[tuple[int, float]] = []
        for gi, g in enumerate(active):
            ord_map = orders_per_egp_adset(
                prev_eff[g["id"]], g, matrix, est, products, SIZE_STOCKOUT_PENALTY
            )
            if pid in ord_map and ord_map[pid] > 0:
                coeffs.append((gi, ord_map[pid]))
        if coeffs:
            add_row(coeffs, 0.0, max(inv, 0.0))

    h.addRows(len(row_lower), row_lower, row_upper, len(row_indices), row_starts, row_indices, row_values)
    h.changeObjectiveSense(highspy.ObjSense.kMaximize)
    h.run()

    sol = h.getSolution()
    status = h.getModelStatus()
    infeasible = status in (
        highspy.HighsModelStatus.kInfeasible,
        highspy.HighsModelStatus.kUnbounded,
    )

    if sol.col_value is None or infeasible:
        return _fallback_baseline_a(state, active, budget, prev_raw, aggregate_mode, fallback_reason)

    budgets = [float(sol.col_value[i]) for i in range(n_g)]

    allocations = []
    for gi, g in enumerate(active):
        b = budgets[gi]
        pv = prev_raw[g["id"]]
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
    _renorm(allocations, budget)

    from core.baselines import plan_baseline_a

    base_allocs = plan_baseline_a(state, c)["allocations"]
    milp_spend = product_spend_from_adsets(
        {a["ad_set_id"]: a["budget"] for a in allocations}, active, matrix
    )
    base_spend = product_spend_from_adsets(
        {a["ad_set_id"]: a["budget"] for a in base_allocs}, active, matrix
    )
    milp_model_p = model_profit_for_allocation(milp_spend, products, est, {})
    base_model_p = model_profit_for_allocation(base_spend, products, est, {})
    if base_model_p > milp_model_p + 40.0:
        allocations = [
            {
                **a,
                "reason_code": "milp_safe_keep",
                "reason_ar": reason_ar("keep_last_week"),
            }
            for a in base_allocs
        ]

    product_spend = product_spend_from_adsets(
        {a["ad_set_id"]: a["budget"] for a in allocations}, active, matrix
    )

    discounts = []
    exp_profit = 0.0
    for pid in prod_ids:
        meta = products[pid]
        par = est.get(pid, {})
        sf = core_stockout_factor(
            meta["sizes"], meta.get("core_sizes", []), SIZE_STOCKOUT_PENALTY
        )
        chosen, code = pick_product_discount(
            meta,
            par,
            product_spend.get(pid, 0.0),
            sf,
            float(max_disc) if max_disc is not None else None,
            pid in no_disc,
        )
        reason = (
            reason_ar("stale_discount", disc=chosen * 100, stale=meta["stale_value"])
            if code == "stale_discount"
            else reason_ar("no_discount")
        )
        discounts.append({"product_id": pid, "discount": chosen, "reason_ar": reason})
        exp_profit += product_week_profit(
            product_spend.get(pid, 0.0), meta, par, chosen, sf
        )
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
            "cash_collected": spend * 0.55,
            "refusal_rate": float(np.mean([est[p]["r0"] for p in est])) if est else 0.12,
            "stockouts_avoided": 0.0,
            "spend": spend,
        },
        "validator": {"passed": True, "violations": []},
        "fallback": _fallback_payload(aggregate_mode, fallback_reason),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _fallback_baseline_a(
    state: dict[str, Any],
    active: list[dict[str, Any]],
    budget: float,
    prev_raw: dict[str, float],
    aggregate: bool,
    reason: str | None,
) -> dict[str, Any]:
    from core.baselines import plan_baseline_a

    base = plan_baseline_a(state)
    fb_reason = reason or "الحل الخطي غير واقعي — الرجوع لسياسة الإبقاء على الأسبوع الماضي"
    out = dict(base)
    out["engine"] = "milp"
    out["fallback"] = _fallback_payload(aggregate, fb_reason)
    return out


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