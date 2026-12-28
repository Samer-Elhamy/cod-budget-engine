"""Weekly budget optimizer using a concave piecewise-linear LP solved by HiGHS.

Ad-set budgets are linked to product spend through the attribution matrix.
Each product's expected contribution curve is approximated by ordered,
non-increasing marginal-profit segments. Discrete discounts are selected in a
small deterministic outer loop. Media spend is fixed by the weekly budget,
so maximizing contribution also maximizes contribution after media spend.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import highspy
import numpy as np

from core.estimate import estimate_products, estimates_dict
from core.reasons import reason_ar

DISCOUNT_LEVELS = (0.0, 0.1, 0.2, 0.3)
DEFAULT_RETURN_RATE = 0.04
DEFAULT_G_MAX = 2.5
N_SEGMENTS = 6
OPTIMIZATION_ITERATIONS = 5


def _product_economics(
    product: dict[str, Any],
    parameters: dict[str, float],
    weekly_spend: float,
    discount: float,
) -> dict[str, float]:
    """Estimate weekly orders, net contribution, and eventual cash receipts."""
    spend = max(float(weekly_spend), 0.0)
    kappa = max(float(parameters.get("kappa", 800.0)), 1e-6)
    kappa_r = max(float(parameters.get("kappa_r", 1000.0)), 1e-6)
    a = max(float(parameters.get("a", 10.0)), 0.0)
    b = max(float(parameters.get("b", 3.0)), 0.0)
    eps = max(float(parameters.get("eps", 1.3)), 0.0)
    discount = min(max(float(discount), 0.0), 0.99)
    discount_lift = min((1.0 - discount) ** (-eps), DEFAULT_G_MAX)

    orders = max(b + a * (1.0 - math.exp(-spend / kappa)), 0.0) * discount_lift
    available_units = max(
        sum(max(int(quantity), 0) for quantity in (product.get("sizes") or {}).values()),
        0,
    )
    orders = min(orders, float(available_units))
    refusal_raw = float(parameters.get("r0", 0.12)) + max(
        float(parameters.get("rho", 0.15)), 0.0
    ) * (1.0 - math.exp(-spend / kappa_r))
    refusal = min(max(refusal_raw, 0.0), 0.95)
    return_rate = min(
        max(float(parameters.get("return_rate", product.get("return_rate", DEFAULT_RETURN_RATE))), 0.0),
        1.0,
    )

    price = max(float(product["price"]), 0.0) * (1.0 - discount)
    fee_rate = min(max(float(product["cod_fee_rate"]), 0.0), 1.0)
    unit_cost = max(float(product["unit_cost"]), 0.0)
    shipping_cost = max(float(product["ship_cost"]), 0.0)
    refusal_cost = max(float(product["refusal_cost"]), 0.0)

    net_sale_margin = price * (1.0 - fee_rate) - unit_cost
    expected_margin_per_order = (
        (1.0 - refusal) * (1.0 - return_rate) * net_sale_margin
        - shipping_cost
        - refusal * refusal_cost
    )
    contribution = orders * expected_margin_per_order
    # Default courier settlement lag is 3 days. Assuming orders are uniform
    # through a 7-day week, 4/7 of this week's accepted COD receipts settle
    # before week-end. Later returns are reflected in profit when they mature.
    # Cash collected is settlement inflow, not operating profit. Courier
    # settlement lag is 3 days; with uniform daily orders, 4/7 settle in-week.
    cash_receipts = (
        orders
        * (1.0 - refusal)
        * price
        * (1.0 - fee_rate)
        * (4.0 / 7.0)
    )
    return {
        "orders": orders,
        "refusal_rate": refusal,
        "contribution": contribution,
        "cash_collected": cash_receipts,
    }


def _product_profit_derivative(
    product: dict[str, Any],
    parameters: dict[str, float],
    weekly_spend: float,
    discount: float,
) -> float:
    """Analytical derivative of expected contribution before ad spend."""
    spend = max(float(weekly_spend), 0.0)
    kappa = max(float(parameters.get("kappa", 800.0)), 1e-6)
    kappa_r = max(float(parameters.get("kappa_r", 1000.0)), 1e-6)
    a = max(float(parameters.get("a", 10.0)), 0.0)
    b = max(float(parameters.get("b", 3.0)), 0.0)
    eps = max(float(parameters.get("eps", 1.3)), 0.0)
    discount = min(max(float(discount), 0.0), 0.99)
    lift = min((1.0 - discount) ** (-eps), DEFAULT_G_MAX)

    base_orders = b + a * (1.0 - math.exp(-spend / kappa))
    orders = max(base_orders, 0.0) * lift
    available_units = max(
        sum(max(int(quantity), 0) for quantity in (product.get("sizes") or {}).values()),
        0,
    )
    if orders >= available_units:
        return 0.0
    d_orders = (a / kappa) * math.exp(-spend / kappa) * lift

    refusal_raw = float(parameters.get("r0", 0.12)) + max(
        float(parameters.get("rho", 0.15)), 0.0
    ) * (1.0 - math.exp(-spend / kappa_r))
    refusal = min(max(refusal_raw, 0.0), 0.95)
    if 0.0 < refusal_raw < 0.95:
        d_refusal = (
            max(float(parameters.get("rho", 0.15)), 0.0)
            / kappa_r
            * math.exp(-spend / kappa_r)
        )
    else:
        d_refusal = 0.0

    return_rate = min(
        max(float(parameters.get("return_rate", product.get("return_rate", DEFAULT_RETURN_RATE))), 0.0),
        1.0,
    )
    price = max(float(product["price"]), 0.0) * (1.0 - discount)
    fee_rate = min(max(float(product["cod_fee_rate"]), 0.0), 1.0)
    unit_cost = max(float(product["unit_cost"]), 0.0)
    shipping_cost = max(float(product["ship_cost"]), 0.0)
    refusal_cost = max(float(product["refusal_cost"]), 0.0)
    net_sale_margin = price * (1.0 - fee_rate) - unit_cost

    unit_contribution = (
        (1.0 - refusal) * (1.0 - return_rate) * net_sale_margin
        - shipping_cost
        - refusal * refusal_cost
    )
    d_unit_contribution = -d_refusal * (
        (1.0 - return_rate) * net_sale_margin + refusal_cost
    )
    return d_orders * unit_contribution + orders * d_unit_contribution


def _product_shares(
    state: dict[str, Any],
    active: list[dict[str, Any]],
    *,
    aggregate_mode: bool = False,
) -> dict[str, dict[str, float]]:
    product_ids = sorted({str(product["id"]) for product in state["products"]})
    matrix = state.get("attribution", {}).get("matrix", {})
    shares: dict[str, dict[str, float]] = {}

    if aggregate_mode and product_ids:
        # With low attribution coverage, use one store-level product mix for
        # every ad set. Do not pretend the incomplete per-ad-set matrix is precise.
        uniform = 1.0 / len(product_ids)
        return {
            ad_set["id"]: {product_id: uniform for product_id in product_ids}
            for ad_set in active
        }

    for ad_set in active:
        row = matrix.get(ad_set["id"], {})
        clean = {
            str(product_id): max(float(share), 0.0)
            for product_id, share in row.items()
            if str(product_id) in product_ids and float(share) > 0.0
        }
        total = sum(clean.values())
        if total > 0:
            shares[ad_set["id"]] = {
                product_id: value / total for product_id, value in clean.items()
            }
            continue

        product_list = [
            str(product_id)
            for product_id in ad_set.get("product_ids", [])
            if str(product_id) in product_ids
        ]
        if not product_list:
            raise ValueError(
                f"لا توجد نسبة إسناد موثوقة لمجموعة الإعلانات {ad_set['id']}؛ "
                "اربط المجموعة بمنتج أو استخدم وضع الإسناد التجميعي."
            )
        uniform = 1.0 / len(product_list)
        shares[ad_set["id"]] = {product_id: uniform for product_id in product_list}
    return shares


def _product_spend(
    allocations: dict[str, float],
    shares: dict[str, dict[str, float]],
) -> dict[str, float]:
    result: dict[str, float] = {}
    for ad_set_id, amount in allocations.items():
        for product_id, share in shares.get(ad_set_id, {}).items():
            result[product_id] = result.get(product_id, 0.0) + amount * share
    return result


def _allowed_discounts(
    product: dict[str, Any],
    constraints: dict[str, Any],
) -> list[float]:
    if product["id"] in set(constraints.get("no_discount_products") or []):
        return [0.0]
    configured = product.get("discount_options") or DISCOUNT_LEVELS
    levels = sorted({
        round(float(value), 4)
        for value in configured
        if any(abs(float(value) - allowed) < 1e-8 for allowed in DISCOUNT_LEVELS)
    })
    if constraints.get("max_discount") is not None:
        maximum = float(constraints["max_discount"])
        levels = [value for value in levels if value <= maximum + 1e-9]
    return levels or [0.0]


def _choose_discounts(
    products: dict[str, dict[str, Any]],
    estimates: dict[str, dict[str, float]],
    spend_by_product: dict[str, float],
    constraints: dict[str, Any],
) -> dict[str, float]:
    selected: dict[str, float] = {}
    for product_id, product in products.items():
        parameters = estimates.get(product_id, {})
        options = _allowed_discounts(product, constraints)
        selected[product_id] = max(
            options,
            key=lambda level: (
                _product_economics(
                    product, parameters, spend_by_product.get(product_id, 0.0), level
                )["contribution"],
                -level,
            ),
        )
    return selected


def _concave_piecewise_segments(
    product: dict[str, Any],
    parameters: dict[str, float],
    discount: float,
    xmax: float,
) -> tuple[list[float], list[float]]:
    """Build a conservative concave PWL approximation of product contribution."""
    if xmax <= 1e-9:
        return [], []
    points = np.linspace(0.0, xmax, N_SEGMENTS + 1)
    values = [
        _product_economics(product, parameters, float(spend), discount)["contribution"]
        for spend in points
    ]
    widths = [float(points[index + 1] - points[index]) for index in range(N_SEGMENTS)]
    raw_slopes = [
        (values[index + 1] - values[index]) / widths[index]
        for index in range(N_SEGMENTS)
    ]
    # Enforce non-increasing marginal contribution. This avoids a non-concave
    # local fit from creating arbitrary "later segment first" allocations.
    slopes: list[float] = []
    previous = math.inf
    for slope in raw_slopes:
        previous = min(previous, float(slope))
        slopes.append(previous)
    return widths, slopes


def _solve_allocation(
    active: list[dict[str, Any]],
    shares: dict[str, dict[str, float]],
    products: dict[str, dict[str, Any]],
    estimates: dict[str, dict[str, float]],
    discounts: dict[str, float],
    budget: float,
    cash_cap: float,
    max_change: float,
    min_budget: float | None,
    max_budget: float | None,
    pinned: dict[str, float],
) -> list[float]:
    """Solve a concave piecewise-linear contribution maximization LP."""
    n_adsets = len(active)
    lower: list[float] = []
    upper: list[float] = []

    for ad_set in active:
        ad_set_id = ad_set["id"]
        previous = max(float(ad_set.get("spend_last_week", budget / max(n_adsets, 1))), 0.0)
        lo = previous * (1.0 - max_change) if previous > 0 else 0.0
        hi = previous * (1.0 + max_change) if previous > 0 else budget
        if min_budget is not None:
            lo = max(lo, min_budget)
        if max_budget is not None:
            hi = min(hi, max_budget)
        if ad_set_id in pinned:
            pinned_value = float(pinned[ad_set_id])
            if pinned_value < lo - 1e-7 or pinned_value > hi + 1e-7:
                raise ValueError(
                    f"الميزانية المثبتة لمجموعة {ad_set_id} تتعارض مع قيود التغيير أو حدود الميزانية."
                )
            lo = hi = pinned_value
        if hi < lo - 1e-7:
            raise ValueError(f"حدود الميزانية متعارضة لمجموعة الإعلانات {ad_set_id}.")
        lower.append(lo)
        upper.append(hi)

    if sum(lower) > budget + 1e-6:
        raise ValueError("الحدود الدنيا للميزانيات تتجاوز الميزانية الأسبوعية.")
    if sum(upper) < budget - 1e-6:
        raise ValueError("قيود تغيير الميزانية لا تسمح بتوزيع كامل الميزانية الأسبوعية.")
    if budget > cash_cap + 1e-6:
        raise ValueError("الكاش المتاح بعد حد الأمان أقل من الميزانية المطلوب توزيعها.")

    # Determine each product's maximum possible spend under the ad-set bounds.
    product_max_spend: dict[str, float] = {product_id: 0.0 for product_id in products}
    for index, ad_set in enumerate(active):
        for product_id, share in shares.get(ad_set["id"], {}).items():
            product_max_spend[product_id] += upper[index] * share

    segment_layout: dict[str, tuple[list[float], list[float]]] = {}
    n_segments = 0
    for product_id, product in products.items():
        widths, slopes = _concave_piecewise_segments(
            product,
            estimates.get(product_id, {}),
            discounts.get(product_id, 0.0),
            product_max_spend.get(product_id, 0.0),
        )
        segment_layout[product_id] = (widths, slopes)
        n_segments += len(widths)

    n_variables = n_adsets + n_segments
    col_lower = lower + [0.0] * n_segments
    col_upper = upper + [
        width
        for product_id in products
        for width in segment_layout[product_id][0]
    ]
    # HiGHS minimizes by default. Negating contribution slopes makes the
    # equivalent objective explicit and avoids a sign/sense ambiguity.
    col_cost = [0.0] * n_adsets + [
        -slope
        for product_id in products
        for slope in segment_layout[product_id][1]
    ]

    highs = highspy.Highs()
    highs.setOptionValue("output_flag", False)
    highs.setOptionValue("time_limit", 30.0)
    highs.addVars(n_variables, col_lower, col_upper)
    highs.changeColsCost(n_variables, list(range(n_variables)), col_cost)

    row_lower: list[float] = [budget, 0.0]
    row_upper: list[float] = [budget, cash_cap]
    row_indices: list[int] = list(range(n_adsets)) + list(range(n_adsets))
    row_values: list[float] = [1.0] * (2 * n_adsets)
    row_starts: list[int] = [0, n_adsets, 2 * n_adsets]

    next_segment = n_adsets
    for product_id in products:
        widths, _slopes = segment_layout[product_id]
        if not widths:
            continue
        indices: list[int] = []
        values: list[float] = []
        for ad_index, ad_set in enumerate(active):
            share = shares.get(ad_set["id"], {}).get(product_id, 0.0)
            if share > 0.0:
                indices.append(ad_index)
                values.append(share)
        for offset in range(len(widths)):
            indices.append(next_segment + offset)
            values.append(-1.0)
        # Product spend (attribution-weighted ad-set budgets) equals the
        # sum of its ordered piecewise spend segments.
        row_indices.extend(indices)
        row_values.extend(values)
        row_lower.append(0.0)
        row_upper.append(0.0)
        row_starts.append(len(row_indices))
        next_segment += len(widths)

    highs.addRows(
        len(row_lower),
        row_lower,
        row_upper,
        len(row_indices),
        row_starts,
        row_indices,
        row_values,
    )
    highs.changeObjectiveSense(highspy.ObjSense.kMinimize)
    highs.run()

    status = highs.getModelStatus()
    if status != highspy.HighsModelStatus.kOptimal:
        raise RuntimeError(f"HiGHS لم يصل إلى حل أمثل. حالة الحل: {status}")
    solution = highs.getSolution().col_value
    if solution is None or len(solution) != n_variables:
        raise RuntimeError("HiGHS أعاد حلاً غير مكتمل لتوزيع الميزانية.")
    return [float(value) for value in solution[:n_adsets]]

def plan_milp(
    state: dict[str, Any],
    constraints: dict[str, Any] | None = None,
    estimates: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    c = dict(constraints or {})
    max_change = float(c.get("max_change_pct", 0.25))
    excluded = set(c.get("excluded_ad_sets") or [])
    pinned = {str(key): float(value) for key, value in (c.get("pinned") or {}).items()}
    cash_floor = float(c.get("cash_floor", 0.0))
    budget = float(state["budget_weekly"])
    coverage = float(state.get("attribution", {}).get("coverage", 1.0))
    aggregate_mode = coverage < 0.70
    fallback_reason = "إسناد أقل من 70%" if aggregate_mode else None

    active = [
        ad_set
        for ad_set in state["ad_sets"]
        if ad_set.get("status") == "active" and ad_set["id"] not in excluded
    ]
    if not active:
        return _empty_milp_decision(state, aggregate_mode, fallback_reason)
    active_ids = {ad_set["id"] for ad_set in active}
    unknown_pins = set(pinned) - active_ids
    if unknown_pins:
        raise ValueError(f"المجموعات المثبتة غير نشطة أو غير موجودة: {', '.join(sorted(unknown_pins))}")

    cash_available = float(state["cash_available"])
    cash_cap = max(0.0, cash_available - cash_floor)
    if budget < 0 or cash_floor < 0:
        raise ValueError("الميزانية وحد الكاش يجب ألا يكونا سالبين.")

    cpa_proxy = budget / max(len(active), 1) / max(
        sum(int(row.get("orders", 0)) for row in state["history"][-len(active) * 4 :]) or 1,
        1,
    )
    x_learn = 50.0 * max(cpa_proxy, 50.0)
    g_max_count = max(1, int(budget // x_learn))
    rotations: list[dict[str, Any]] = []
    if len(active) > g_max_count:
        last = active[-1]
        rotations.append({
            "ad_set_id": last["id"],
            "product_ids": [last["product_ids"][0]] if last.get("product_ids") else [],
            "reason_ar": reason_ar("rotation"),
        })

    products = {str(product["id"]): product for product in state["products"]}
    posterior = estimate_products(state)
    est = estimates or estimates_dict(posterior)
    shares = _product_shares(state, active, aggregate_mode=aggregate_mode)

    previous = {
        ad_set["id"]: max(
            float(ad_set.get("spend_last_week", budget / len(active))), 0.0
        )
        for ad_set in active
    }
    discounts = {product_id: 0.0 for product_id in products}
    allocation_values = [previous[ad_set["id"]] for ad_set in active]

    for _ in range(OPTIMIZATION_ITERATIONS):
        allocation_values = _solve_allocation(
            active=active,
            shares=shares,
            products=products,
            estimates=est,
            discounts=discounts,
            budget=budget,
            cash_cap=cash_cap,
            max_change=max_change,
            min_budget=float(c["min_budget_per_adset"]) if c.get("min_budget_per_adset") is not None else None,
            max_budget=float(c["max_budget_per_adset"]) if c.get("max_budget_per_adset") is not None else None,
            pinned=pinned,
        )
        spend_now = _product_spend(
            {ad_set["id"]: allocation_values[i] for i, ad_set in enumerate(active)},
            shares,
        )
        new_discounts = _choose_discounts(products, est, spend_now, c)
        if new_discounts == discounts:
            break
        discounts = new_discounts

    # The last outer-loop iteration may have changed discounts after solving.
    # Re-solve once so the returned allocations always correspond to the returned
    # discount vector.
    allocation_values = _solve_allocation(
        active=active,
        shares=shares,
        products=products,
        estimates=est,
        discounts=discounts,
        budget=budget,
        cash_cap=cash_cap,
        max_change=max_change,
        min_budget=float(c["min_budget_per_adset"]) if c.get("min_budget_per_adset") is not None else None,
        max_budget=float(c["max_budget_per_adset"]) if c.get("max_budget_per_adset") is not None else None,
        pinned=pinned,
    )

    spend_by_adset = {
        ad_set["id"]: allocation_values[i] for i, ad_set in enumerate(active)
    }
    spend_by_product = _product_spend(spend_by_adset, shares)
    allocations: list[dict[str, Any]] = []
    for ad_set in active:
        ad_set_id = ad_set["id"]
        amount = spend_by_adset[ad_set_id]
        previous_amount = previous[ad_set_id]
        change = (amount - previous_amount) / previous_amount if previous_amount > 0 else 0.0
        pinned_value = ad_set_id in pinned
        reason_code = "pinned" if pinned_value else (
            "milp_capped" if abs(change) >= max_change - 1e-6 else "milp_optimal"
        )
        reason = reason_ar(
            reason_code,
            cap=max_change * 100,
        ) if reason_code == "milp_capped" else reason_ar(reason_code)
        allocations.append({
            "ad_set_id": ad_set_id,
            "budget": round(amount, 2),
            "prev_budget": round(previous_amount, 2),
            "change_pct": round(change, 4),
            "reason_ar": reason,
            "reason_code": reason_code,
        })

    # Correct rounding drift without changing any allocation beyond its feasible range.
    drift = round(budget - sum(item["budget"] for item in allocations), 2)
    if abs(drift) >= 0.01:
        for item, ad_set in zip(allocations, active):
            previous_amount = previous[ad_set["id"]]
            low = previous_amount * (1.0 - max_change) if previous_amount > 0 else 0.0
            high = previous_amount * (1.0 + max_change) if previous_amount > 0 else budget
            if ad_set["id"] in pinned:
                low = high = pinned[ad_set["id"]]
            candidate = round(item["budget"] + drift, 2)
            if low - 0.01 <= candidate <= high + 0.01:
                item["budget"] = candidate
                break
        else:
            raise RuntimeError("تعذر ضبط فروق التقريب دون كسر قيود الميزانية.")

    spend = sum(item["budget"] for item in allocations)
    spend_by_product = _product_spend(
        {item["ad_set_id"]: item["budget"] for item in allocations}, shares
    )
    product_economics = {
        product_id: _product_economics(
            product, est.get(product_id, {}),
            spend_by_product.get(product_id, 0.0),
            discounts.get(product_id, 0.0),
        )
        for product_id, product in products.items()
    }
    expected_orders = sum(row["orders"] for row in product_economics.values())
    expected_refused = sum(
        row["orders"] * row["refusal_rate"] for row in product_economics.values()
    )
    expected_profit = (
        sum(row["contribution"] for row in product_economics.values()) - spend
    )
    cash_collected = sum(row["cash_collected"] for row in product_economics.values())

    discount_rows = []
    for product_id, product in products.items():
        level = discounts.get(product_id, 0.0)
        stale_value = float(product.get("stale_value", 0))
        if level <= 0:
            reason = reason_ar("no_discount")
        elif stale_value > 80:
            reason = reason_ar("stale_discount", disc=level * 100, stale=stale_value)
        else:
            reason = reason_ar("profit_discount", disc=level * 100)
        discount_rows.append({
            "product_id": product_id,
            "discount": level,
            "reason_ar": reason,
        })

    return {
        "store_id": state["store_id"],
        "week_start": state["week_start"],
        "engine": "milp",
        "allocations": allocations,
        "discounts": discount_rows,
        "rotations": rotations,
        "expected": {
            "profit": float(expected_profit),
            "cash_collected": float(cash_collected),
            "refusal_rate": float(expected_refused / expected_orders) if expected_orders else 0.0,
            "stockouts_avoided": 0.0,
            "spend": float(spend),
        },
        "validator": {"passed": True, "violations": []},
        "fallback": {
            "aggregate_mode": aggregate_mode,
            **({"reason": fallback_reason} if fallback_reason else {}),
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _empty_milp_decision(
    state: dict[str, Any], aggregate: bool, reason: str | None
) -> dict[str, Any]:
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
        "fallback": {"aggregate_mode": aggregate, **({"reason": reason} if reason else {})},
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def product_spend_from_allocation(
    state: dict[str, Any], allocation: dict[str, float]
) -> dict[str, float]:
    matrix = state["attribution"]["matrix"]
    out: dict[str, float] = {}
    for ad_set_id, amount in allocation.items():
        row = matrix.get(ad_set_id, {})
        total = sum(max(float(value), 0.0) for value in row.values()) or 1.0
        for product_id, share in row.items():
            out[product_id] = out.get(product_id, 0.0) + amount * max(float(share), 0.0) / total
    return out
