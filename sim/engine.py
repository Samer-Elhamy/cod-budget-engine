"""Daily simulation core."""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

import numpy as np

from sim.causes import apply_cause_modifiers, causes_by_id, load_all_causes
from sim.config import SimConfig, default_store_layout, default_true_params
from sim.rng import CRN

PolicyFn = Callable[[dict[str, Any], int], dict[str, Any]]


def discount_multiplier(d: float, eps: float, g_max: float) -> float:
    if d <= 0:
        return 1.0
    return min((1.0 - d) ** (-eps), g_max)


def refusal_rate(r0: float, rho: float, kappa_r: float, x_tilde: float) -> float:
    return float(r0 + rho * (1.0 - math.exp(-max(x_tilde, 0.0) / max(kappa_r, 1e-6))))


def saturating_demand(b: float, a: float, kappa: float, adstock: float, g: float) -> float:
    return (b + a * (1.0 - math.exp(-max(adstock, 0.0) / max(kappa, 1e-6)))) * g


def expected_daily_orders(
    weekly_demand: float,
    daily_conversion_signal: float,
    *,
    days_per_week: int = 7,
) -> float:
    """Convert a weekly demand estimate and daily conversion signal to a daily rate."""
    days = max(int(days_per_week), 1)
    return max(
        0.1 * max(float(weekly_demand), 0.0) / days
        + 0.9 * max(float(daily_conversion_signal), 0.0),
        0.0,
    )


@dataclass
class ProductRuntime:
    inventory: dict[str, int]
    adstock: float = 0.0
    discount: float = 0.0
    price: float = 0.0


@dataclass
class SimState:
    week_start: date
    cash: float
    products: dict[str, ProductRuntime]
    prev_budgets: dict[str, float] = field(default_factory=dict)
    pending_cash: deque = field(default_factory=deque)
    refused_returns: deque = field(default_factory=deque)
    post_delivery_returns: deque = field(default_factory=deque)


def _week_start(base: date, week_idx: int) -> str:
    return (base + timedelta(days=7 * week_idx)).isoformat()


def allocate_spend_to_products(
    spend_by_adset: dict[str, float],
    matrix: dict[str, dict[str, float]],
    product_ids: set[str],
) -> dict[str, float]:
    x: dict[str, float] = {pid: 0.0 for pid in product_ids}
    for g_id, amount in spend_by_adset.items():
        row = matrix.get(g_id, {})
        if not row:
            continue
        total_share = sum(row.values()) or 1.0
        for pid, share in row.items():
            if pid in x:
                x[pid] += amount * (share / total_share)
    return x


def simulate_week(
    crn: CRN,
    week_idx: int,
    layout: dict[str, Any],
    true_params: dict[str, dict[str, float]],
    runtime: SimState,
    config: SimConfig,
    spend_by_adset: dict[str, float],
    discounts: dict[str, float],
    rotations: dict[str, list[str]] | None = None,
    active_causes: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, float], SimState]:
    """Simulate one week; return history rows, weekly KPIs, updated runtime."""
    rotations = rotations or {}
    active_causes = active_causes or []
    matrix = layout["attribution"]["matrix"]
    product_ids = {p["id"] for p in layout["products"]}
    prod_meta = {p["id"]: p for p in layout["products"]}

    for g_id, pids in rotations.items():
        if g_id in matrix and pids:
            share = 1.0 / len(pids)
            matrix[g_id] = {pid: share for pid in pids}

    weekly_change_penalty = 1.0
    for g_id, spend in spend_by_adset.items():
        prev = runtime.prev_budgets.get(g_id, spend)
        if prev > 0:
            chg = abs(spend - prev) / prev
            if chg > config.learning_phase_change_threshold:
                weekly_change_penalty = min(weekly_change_penalty, config.learning_phase_penalty)
    runtime.prev_budgets = dict(spend_by_adset)

    x_by_product = allocate_spend_to_products(spend_by_adset, matrix, product_ids)
    accum: dict[tuple[str, str], dict[str, Any]] = {}
    return_adjustments: list[dict[str, Any]] = []
    current_week_start = _week_start(runtime.week_start, week_idx)

    weekly_profit = 0.0
    weekly_cash_in = 0.0
    weekly_spend = 0.0
    total_orders = 0
    total_refused = 0

    for day in range(config.days_per_week):
        rng = crn.stream("day", week_idx, day)
        for pid in product_ids:
            meta = prod_meta[pid]
            pr = runtime.products[pid]
            pr.discount = float(discounts.get(pid, pr.discount))
            base_p = true_params.get(pid, default_true_params()["p1"])
            p_mod = apply_cause_modifiers(base_p, active_causes, pid, week_idx)
            for cause in active_causes:
                sp = cause.get("sim_params") or {}
                if sp.get("product_id") == pid and "price_delta" in sp:
                    start = int(sp.get("start_week", 0))
                    end = sp.get("end_week")
                    if week_idx >= start and (end is None or week_idx <= int(end)):
                        pr.price = meta["price"] + float(sp["price_delta"])
                    else:
                        pr.price = meta["price"]
                else:
                    pr.price = meta["price"]
            if pr.price <= 0:
                pr.price = meta["price"]

            x_tilde = x_by_product.get(pid, 0.0) / config.days_per_week
            lam = float(p_mod.get("lam", 0.5))
            # Estimation uses weekly spend and weekly order counts. Update adstock
            # once per week in the same units rather than accumulating daily spend.
            if day == 0:
                pr.adstock = x_by_product.get(pid, 0.0) + lam * pr.adstock

            g = discount_multiplier(pr.discount, float(p_mod.get("eps", 1.3)), config.g_max)
            demand = saturating_demand(
                float(p_mod.get("b", 3)),
                float(p_mod.get("a", 10)),
                float(p_mod.get("kappa", 800)),
                pr.adstock,
                g,
            )
            demand *= weekly_change_penalty

            ctr_mult = float(p_mod.get("ctr_mult", 1.0))
            cvr_mult = float(p_mod.get("cvr_mult", 1.0))
            imp = max(x_tilde / max(config.impression_cpm_egp / 1000.0, 1e-6), 0.0)
            clicks = imp * config.ctr * ctr_mult
            conv_signal = clicks * config.cvr_base * cvr_mult
            core_oos = any(
                pr.inventory.get(size, 0) <= 0 for size in meta.get("core_sizes", [])
            )
            # Apply stockout loss at the actual size-allocation step below.
            # Do not also reduce expected orders here, or the same stockout would
            # be penalized twice.
            orders_float = expected_daily_orders(
                demand,
                conv_signal,
                days_per_week=config.days_per_week,
            )
            # demand is a weekly estimate; conv_signal is already a daily conversion rate.
            orders = int(rng.poisson(max(orders_float, 0.01)))

            weights = meta["size_weights"]
            sizes = list(weights.keys())
            w = np.array([weights[s] for s in sizes], dtype=float)
            w /= w.sum() if w.sum() else 1.0

            size_sales: dict[str, int] = defaultdict(int)
            placed_orders = 0
            delivered = 0
            refused = 0
            returned = 0
            revenue = 0.0

            r_t = refusal_rate(
                float(p_mod.get("r0", 0.12)),
                float(p_mod.get("rho", 0.15)),
                float(p_mod.get("kappa_r", 1000)),
                x_tilde * config.days_per_week,
            )

            for _ in range(orders):
                sz = rng.choice(sizes, p=w)
                if pr.inventory.get(sz, 0) <= 0:
                    if core_oos and sz in meta.get("core_sizes", []):
                        continue
                    # substitute or lost sale
                    alt = next((s for s in sizes if pr.inventory.get(s, 0) > 0), None)
                    if alt is None:
                        continue
                    sz = alt
                pr.inventory[sz] = max(pr.inventory[sz] - 1, 0)
                placed_orders += 1
                size_sales[sz] += 1
                if rng.random() < r_t:
                    refused += 1
                    runtime.refused_returns.append(
                        (config.refusal_return_lag_days, pid, sz)
                    )
                else:
                    delivered += 1
                    price_net = pr.price * (1.0 - pr.discount)
                    revenue += price_net
                    cash_amt = price_net * (1.0 - meta["cod_fee_rate"])
                    runtime.pending_cash.append(
                        (config.courier_settlement_lag_days, cash_amt)
                    )
                    if rng.random() < 0.04:
                        runtime.post_delivery_returns.append(
                            (
                                config.return_after_delivery_days,
                                pid,
                                next(
                                    (
                                        group["id"]
                                        for group in layout["ad_sets"]
                                        if pid in group.get("product_ids", [])
                                    ),
                                    layout["ad_sets"][0]["id"],
                                ),
                                sz,
                                cash_amt,
                                cash_amt - meta["unit_cost"],
                                price_net,
                                current_week_start,
                            )
                        )

            phi = meta["cod_fee_rate"]
            unit_cost = meta["unit_cost"]
            shipping_cost = meta["ship_cost"]
            refusal_cost = meta["refusal_cost"]
            realized_sale_contribution = delivered * (
                pr.price * (1.0 - pr.discount) * (1.0 - phi) - unit_cost
            )
            # Shipping is paid for every attempted delivery; refusal handling is
            # charged only for refused orders. The stochastic outcomes are already
            # reflected in delivered/refused, so refusal probability is not applied twice.
            day_profit = (
                realized_sale_contribution
                - placed_orders * shipping_cost
                - refused * refusal_cost
                - x_tilde
            )
            runtime.cash -= placed_orders * shipping_cost + refused * refusal_cost + x_tilde
            weekly_profit += day_profit
            weekly_spend += x_tilde
            total_orders += placed_orders
            total_refused += refused

            ad_set_id = next(
                (
                    g["id"]
                    for g in layout["ad_sets"]
                    if pid in g.get("product_ids", [])
                ),
                layout["ad_sets"][0]["id"],
            )
            key = (pid, ad_set_id)
            if key not in accum:
                accum[key] = {
                    "week_start": _week_start(runtime.week_start, week_idx),
                    "product_id": pid,
                    "ad_set_id": ad_set_id,
                    "spend": 0.0,
                    "impressions": 0,
                    "clicks": 0,
                    "orders": 0,
                    "delivered": 0,
                    "refused": 0,
                    "returned": 0,
                    "revenue": 0.0,
                    "returned_revenue": 0.0,
                    "size_sales": defaultdict(int),
                }
            row = accum[key]
            row["spend"] += x_tilde
            row["impressions"] += int(imp)
            row["clicks"] += int(clicks)
            row["orders"] += placed_orders
            row["delivered"] += delivered
            row["refused"] += refused
            row["returned"] += returned
            row["revenue"] += revenue
            for sz, cnt in size_sales.items():
                row["size_sales"][sz] += cnt

        new_pending = deque()
        while runtime.pending_cash:
            lag, amt = runtime.pending_cash.popleft()
            lag -= 1
            if lag <= 0:
                runtime.cash += amt
                weekly_cash_in += amt
            else:
                new_pending.append((lag, amt))
        runtime.pending_cash = new_pending

        new_ref = deque()
        while runtime.refused_returns:
            lag, pid, sz = runtime.refused_returns.popleft()
            lag -= 1
            if lag <= 0:
                product_runtime = runtime.products.get(pid)
                if product_runtime is not None and sz in product_runtime.inventory:
                    product_runtime.inventory[sz] += 1
            else:
                new_ref.append((lag, pid, sz))
        runtime.refused_returns = new_ref

        new_ret = deque()
        while runtime.post_delivery_returns:
            (
                lag,
                pid,
                ad_set_id,
                sz,
                refund_cash,
                reversed_contribution,
                refund_revenue,
                order_week_start,
            ) = runtime.post_delivery_returns.popleft()
            lag -= 1
            if lag <= 0:
                product_runtime = runtime.products.get(pid)
                if product_runtime is not None and sz in product_runtime.inventory:
                    product_runtime.inventory[sz] += 1
                runtime.cash -= refund_cash
                weekly_cash_in -= refund_cash
                weekly_profit -= reversed_contribution

                # Attribute the refund to the original order cohort. This keeps
                # the return-rate denominator and numerator in the same mature
                # cohort instead of biasing estimates toward the return event week.
                return_adjustments.append({
                    "week_start": order_week_start,
                    "product_id": pid,
                    "ad_set_id": ad_set_id,
                    "spend": 0.0,
                    "impressions": 0,
                    "clicks": 0,
                    "orders": 0,
                    "delivered": 0,
                    "refused": 0,
                    "returned": 1,
                    "revenue": 0.0,
                    "returned_revenue": refund_revenue,
                    "size_sales": {},
                })
            else:
                new_ret.append(
                    (
                        lag,
                        pid,
                        ad_set_id,
                        sz,
                        refund_cash,
                        reversed_contribution,
                        refund_revenue,
                        order_week_start,
                    )
                )
        runtime.post_delivery_returns = new_ret

    history_rows: list[dict[str, Any]] = []
    for row in accum.values():
        ss = dict(row["size_sales"])
        history_rows.append(
            {
                "week_start": row["week_start"],
                "product_id": row["product_id"],
                "ad_set_id": row["ad_set_id"],
                "spend": round(row["spend"], 2),
                "impressions": row["impressions"],
                "clicks": row["clicks"],
                "orders": row["orders"],
                "delivered": row["delivered"],
                "refused": row["refused"],
                "returned": row["returned"],
                "revenue": round(row["revenue"], 2),
                "returned_revenue": round(row["returned_revenue"], 2),
                "size_sales": ss,
            }
        )

    history_rows.extend(return_adjustments)

    kpis = {
        "profit": weekly_profit,
        "cash_collected": weekly_cash_in,
        "spend": sum(spend_by_adset.values()),
        "refusal_rate": (total_refused / total_orders) if total_orders else 0.0,
    }
    return history_rows, kpis, runtime


def run_simulation(
    policy_fn: PolicyFn,
    seed: int,
    weeks: int,
    config: SimConfig | None = None,
    layout: dict[str, Any] | None = None,
    true_params: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    config = config or SimConfig(seed=seed, weeks=weeks)
    layout = layout or default_store_layout()
    true_params = true_params or default_true_params()
    crn = CRN(seed)

    all_causes = causes_by_id(load_all_causes())
    active_ids = config.active_cause_ids or [c["id"] for c in load_all_causes() if not c.get("sealed")]
    if config.sealed_cause_ids:
        active_ids = list(active_ids) + list(config.sealed_cause_ids)
    active_causes = [all_causes[cid] for cid in active_ids if cid in all_causes]

    coverage = float(layout["attribution"]["coverage"])
    for cause in active_causes:
        sp = cause.get("sim_params") or {}
        if "coverage_mult" in sp:
            coverage *= float(sp["coverage_mult"])
    layout = dict(layout)
    layout["attribution"] = dict(layout["attribution"])
    layout["attribution"]["coverage"] = min(max(coverage, 0.0), 1.0)

    base_date = date(2025, 1, 6)
    products_rt: dict[str, ProductRuntime] = {}
    for p in layout["products"]:
        products_rt[p["id"]] = ProductRuntime(
            inventory=dict(p["sizes"]),
            price=p["price"],
        )

    runtime = SimState(
        week_start=base_date,
        cash=float(layout.get("cash_available", 0)),
        products=products_rt,
    )

    history: list[dict[str, Any]] = []
    weekly_kpis: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []

    for w in range(weeks):
        state_snapshot = build_state_snapshot(layout, history, runtime, w, base_date)
        decision = policy_fn(state_snapshot, w)
        decisions.append(decision)

        spend = {a["ad_set_id"]: float(a["budget"]) for a in decision.get("allocations", [])}
        discounts = {d["product_id"]: float(d["discount"]) for d in decision.get("discounts", [])}
        rotations = {
            r["ad_set_id"]: list(r["product_ids"]) for r in decision.get("rotations", [])
        }

        rows, kpis, runtime = simulate_week(
            crn,
            w,
            layout,
            true_params,
            runtime,
            config,
            spend,
            discounts,
            rotations,
            active_causes,
        )
        history.extend(rows)
        weekly_kpis.append(kpis)

    total_profit = sum(k["profit"] for k in weekly_kpis)
    return {
        "history": history,
        "weekly_kpis": weekly_kpis,
        "decisions": decisions,
        "total_profit": total_profit,
        "final_cash": runtime.cash,
        "final_runtime": runtime,
    }


def build_state_snapshot(
    layout: dict[str, Any],
    history: list[dict[str, Any]],
    runtime: SimState,
    week_idx: int,
    base_date: date,
) -> dict[str, Any]:
    spend_last: dict[str, float] = defaultdict(float)
    for row in history:
        if row["week_start"] == _week_start(base_date, week_idx - 1):
            spend_last[row["ad_set_id"]] += row["spend"]

    ad_sets = []
    for g in layout["ad_sets"]:
        ad_sets.append(
            {
                **g,
                "spend_last_week": spend_last.get(g["id"], g.get("spend_last_week", 0.0)),
            }
        )

    products = []
    for p in layout["products"]:
        pr = runtime.products[p["id"]]
        products.append({**p, "sizes": dict(pr.inventory)})

    return {
        "store_id": layout["store_id"],
        "week_start": _week_start(base_date, week_idx),
        "budget_weekly": layout["budget_weekly"],
        "cash_available": runtime.cash,
        "currency": "EGP",
        "ad_sets": ad_sets,
        "products": products,
        "history": list(history),
        "attribution": layout["attribution"],
    }