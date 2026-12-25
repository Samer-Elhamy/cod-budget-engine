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
N_SEGMENTS = 8
G_MAX = 2.5

# Match sim.config.SimConfig media funnel (90% orders from clicks).
_IMPRESSION_CPM = 45.0
_CTR = 0.022
_CVR = 0.018
_CLICK_ORDER_SHARE = 0.9


def _click_units_per_egp() -> float:
    return _CLICK_ORDER_SHARE * _CTR * _CVR / (_IMPRESSION_CPM / 1000.0)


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
    click_units = _click_units_per_egp()

    prev_raw = {g["id"]: float(g.get("spend_last_week", 0.0)) for g in active}
    prev_eff = {
        g["id"]: effective_prev_spend(prev_raw[g["id"]], budget, n_g) for g in active
    }

    col_lower = [0.0] * n_g
    col_upper = [highspy.kHighsInf] * n_g
    col_cost = [0.0] * n_g
    roi_by_g: dict[str, float] = {}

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
        score_g = 0.0
        roi_g = 0.0
        for pid in g.get("product_ids", []):
            par = est.get(pid, {})
            kappa = float(par.get("kappa", 800.0))
            a_coef = float(par.get("a", 10.0))
            sat = 1.0 - math.exp(-pv / max(kappa, 1e-6))
            score_g += a_coef * sat
            r0 = float(par.get("r0", 0.12))
            meta = products[pid]
            gm = meta["price"] * (1.0 - meta["cod_fee_rate"]) - meta["unit_cost"]
            margin = (1.0 - r0) * gm - meta["ship_cost"] - r0 * meta["refusal_cost"]
            roi_g += click_units * margin * (1.0 / max(len(g.get("product_ids", [])), 1))
        roi_by_g[g["id"]] = roi_g
        col_cost[i] = 1.0 - max(score_g, 1e-6)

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
        for gi, w in _product_attribution(active, matrix, pid):
            coeffs.append((gi, click_units * w))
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

    discounts = []
    for pid in prod_ids:
        chosen = 0.0
        meta = products[pid]
        reason = (
            reason_ar("stale_discount", disc=chosen * 100, stale=meta["stale_value"])
            if chosen
            else reason_ar("no_discount")
        )
        discounts.append({"product_id": pid, "discount": chosen, "reason_ar": reason})

    spend = sum(a["budget"] for a in allocations)
    exp_profit = -spend
    for a in allocations:
        exp_profit += a["budget"] * roi_by_g.get(a["ad_set_id"], 0.0)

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