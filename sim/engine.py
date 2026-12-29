"""Simulation core: weekly demand model executed in daily steps."""

from __future__ import annotations

import math
from collections import defaultdict, deque
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable, Iterable

import numpy as np

from sim.causes import apply_cause_modifiers, cause_is_active, causes_by_id, load_all_causes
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


@dataclass
class ProductRuntime:
    inventory: dict[str, int]
    adstock: float = 0.0
    discount: float = 0.0
    price: float = 0.0
    adstock_initialized: bool = False
    target_inventory: dict[str, int] = field(default_factory=dict)


@dataclass
class SimState:
    week_start: date
    cash: float
    products: dict[str, ProductRuntime]
    prev_budgets: dict[str, float] = field(default_factory=dict)
    pending_cash: deque = field(default_factory=deque)
    refused_returns: deque = field(default_factory=deque)
    post_delivery_returns: deque = field(default_factory=deque)


def realized_margin(
    delivered: int,
    refused: int,
    returned: int,
    price_eff: float,
    phi: float,
    unit_cost: float,
    ship_cost: float,
    refusal_cost: float,
) -> float:
    """Contribution margin of shipped orders before ad spend.

    In expectation (with no returns) this equals ``m * shipped`` from the
    plan. Post-delivery returns reverse revenue and product cost; outbound
    shipping is still paid.
    """
    kept = delivered - returned
    shipped = delivered + refused
    return kept * (price_eff * (1.0 - phi) - unit_cost) - shipped * ship_cost - refused * refusal_cost


def _week_start(base: date, week_idx: int) -> str:
    return (base + timedelta(days=7 * week_idx)).isoformat()


def allocate_spend_to_products(
    spend_by_adset: dict[str, float],
    matrix: dict[str, dict[str, float]],
    product_ids: Iterable[str],
) -> dict[str, float]:
    ordered_product_ids = sorted(set(product_ids))
    x: dict[str, float] = {pid: 0.0 for pid in ordered_product_ids}
    for g_id, amount in spend_by_adset.items():
        row = matrix.get(g_id, {})
        if not row:
            continue
        total_share = sum(row.values()) or 1.0
        for pid in sorted(row):
            share = row[pid]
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
    # Never mutate the caller's attribution map; policy rotations are week-local.
    matrix = deepcopy(layout["attribution"]["matrix"])
    product_ids = sorted(p["id"] for p in layout["products"])
    prod_meta = {p["id"]: p for p in layout["products"]}

    for g_id, pids in rotations.items():
        valid_pids = sorted({pid for pid in pids if pid in prod_meta})
        if g_id in matrix and valid_pids:
            share = 1.0 / len(valid_pids)
            matrix[g_id] = {pid: share for pid in valid_pids}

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

    weekly_profit = 0.0
    weekly_cash_in = 0.0
    weekly_cash_out = 0.0
    total_orders = 0
    total_refused = 0
    total_unfilled = 0

    # Weekly model: adstock and expected demand are computed once per week.
    week_model: dict[str, dict[str, Any]] = {}
    for pid in product_ids:
        meta = prod_meta[pid]
        pr = runtime.products[pid]
        pr.discount = float(discounts.get(pid, pr.discount))
        base_p = true_params.get(pid, default_true_params()["p1"])
        p_mod = apply_cause_modifiers(base_p, active_causes, pid, week_idx)

        price_delta = 0.0
        forced_stockout = False
        for cause in active_causes:
            sp = cause.get("sim_params") or {}
            if sp.get("product_id") not in (None, pid) or not cause_is_active(sp, week_idx):
                continue
            price_delta += float(sp.get("price_delta", 0.0))
            forced_stockout = forced_stockout or bool(sp.get("core_stockout", False))
        pr.price = meta["price"] + price_delta
        if pr.price <= 0:
            pr.price = meta["price"]

        core_sizes = list(meta.get("core_sizes", []))
        blocked_sizes = set(core_sizes) if forced_stockout else set()
        for size in blocked_sizes:
            pr.inventory[size] = 0
        if config.replenish_inventory:
            # Units in transit back to stock count toward the target.
            in_transit: dict[str, int] = defaultdict(int)
            for queue in (runtime.refused_returns, runtime.post_delivery_returns):
                for _, q_pid, q_size in queue:
                    if q_pid == pid:
                        in_transit[q_size] += 1
            for size, target in pr.target_inventory.items():
                if size in blocked_sizes:
                    continue
                need = target - pr.inventory.get(size, 0) - in_transit[size]
                if need > 0:
                    pr.inventory[size] = pr.inventory.get(size, 0) + need
                    weekly_cash_out += need * meta["unit_cost"]

        x_week = x_by_product.get(pid, 0.0)
        lam = min(max(float(p_mod.get("lam", 0.3)), 0.0), 0.95)
        if pr.adstock_initialized or pr.adstock > 0:
            pr.adstock = x_week + lam * pr.adstock
        else:
            # The store is already advertising: start at steady state.
            pr.adstock = x_week / (1.0 - lam)
        pr.adstock_initialized = True

        eps = float(p_mod.get("eps", 1.3))
        g = discount_multiplier(pr.discount, eps, config.g_max)
        if price_delta:
            g *= min((pr.price / meta["price"]) ** (-eps), config.g_max)
        funnel_mult = float(p_mod.get("ctr_mult", 1.0)) * float(p_mod.get("cvr_mult", 1.0))
        demand_week = saturating_demand(
            float(p_mod.get("b", 8.0)),
            float(p_mod.get("a", 70.0)) * funnel_mult,
            float(p_mod.get("kappa", 6000.0)),
            pr.adstock,
            g,
        ) * weekly_change_penalty
        r_t = refusal_rate(
            float(p_mod.get("r0", 0.14)),
            float(p_mod.get("rho", 0.10)),
            float(p_mod.get("kappa_r", 5000.0)),
            x_week,
        )
        week_model[pid] = {
            "x_day": x_week / config.days_per_week,
            "demand_day": demand_week / config.days_per_week,
            "r": min(max(r_t, 0.0), 1.0),
            "ctr_mult": float(p_mod.get("ctr_mult", 1.0)),
            "blocked": blocked_sizes,
        }

    runtime.cash -= weekly_cash_out

    for day in range(config.days_per_week):
        rng = crn.stream("day", week_idx, day)
        for pid in product_ids:
            meta = prod_meta[pid]
            pr = runtime.products[pid]
            model = week_model[pid]
            core_sizes = meta.get("core_sizes", [])

            x_day = model["x_day"]
            demand = model["demand_day"]
            r_t = model["r"]
            for size in model["blocked"]:
                pr.inventory[size] = 0
            core_oos = any(pr.inventory.get(size, 0) <= 0 for size in core_sizes)
            if core_oos:
                demand *= 1.0 - config.size_stockout_penalty

            imp = max(x_day / max(config.impression_cpm_egp / 1000.0, 1e-6), 0.0)
            clicks = imp * config.ctr * model["ctr_mult"]
            demand_orders = int(rng.poisson(max(demand, 0.0)))

            weights = meta["size_weights"]
            sizes = list(weights.keys())
            w = np.array([weights[s] for s in sizes], dtype=float)
            w /= w.sum() if w.sum() else 1.0

            size_sales: dict[str, int] = defaultdict(int)
            delivered = 0
            refused = 0
            returned = 0
            revenue = 0.0
            p_eff = pr.price * (1.0 - pr.discount)
            phi = meta["cod_fee_rate"]
            c = meta["unit_cost"]
            h = meta["ship_cost"]
            k = meta["refusal_cost"]

            for _ in range(demand_orders):
                sz = rng.choice(sizes, p=w)
                if pr.inventory.get(sz, 0) <= 0:
                    if core_oos and sz in core_sizes:
                        continue
                    alt = next((s for s in sizes if pr.inventory.get(s, 0) > 0), None)
                    if alt is None:
                        continue
                    sz = alt
                pr.inventory[sz] -= 1
                size_sales[sz] += 1
                if rng.random() < r_t:
                    refused += 1
                    if sz not in model["blocked"]:
                        runtime.refused_returns.append((config.refusal_return_lag_days, pid, sz))
                else:
                    delivered += 1
                    if rng.random() < config.post_delivery_return_rate:
                        returned += 1
                        if sz not in model["blocked"]:
                            runtime.post_delivery_returns.append((config.return_after_delivery_days, pid, sz))
                    else:
                        revenue += p_eff
                        cash_amt = p_eff * (1.0 - phi)
                        runtime.pending_cash.append((config.courier_settlement_lag_days, cash_amt))

            shipped = delivered + refused
            weekly_profit += realized_margin(delivered, refused, returned, p_eff, phi, c, h, k) - x_day
            day_cash_out = x_day + shipped * h + refused * k
            runtime.cash -= day_cash_out
            weekly_cash_out += day_cash_out
            total_orders += shipped
            total_refused += refused
            total_unfilled += demand_orders - shipped

            ad_set_id = next(
                (
                    group["id"]
                    for group in layout["ad_sets"]
                    if pid in group.get("product_ids", [])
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
                    "size_sales": defaultdict(int),
                }
            row = accum[key]
            row["spend"] += x_day
            row["impressions"] += int(imp)
            row["clicks"] += int(clicks)
            row["orders"] += shipped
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
                runtime.products[pid].inventory[sz] += 1
            else:
                new_ref.append((lag, pid, sz))
        runtime.refused_returns = new_ref

        new_ret = deque()
        while runtime.post_delivery_returns:
            lag, pid, sz = runtime.post_delivery_returns.popleft()
            lag -= 1
            if lag <= 0:
                runtime.products[pid].inventory[sz] += 1
            else:
                new_ret.append((lag, pid, sz))
        runtime.post_delivery_returns = new_ret

    history_rows: list[dict[str, Any]] = []
    for row in accum.values():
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
                "size_sales": dict(row["size_sales"]),
            }
        )

    kpis = {
        "profit": weekly_profit,
        "cash_collected": weekly_cash_in,
        "spend": sum(spend_by_adset.values()),
        "refusal_rate": (total_refused / total_orders) if total_orders else 0.0,
        "cash_out": weekly_cash_out,
        "net_cash_flow": weekly_cash_in - weekly_cash_out,
        "cash_balance": runtime.cash,
        "orders": total_orders,
        "unfilled_demand": total_unfilled,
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

    base_coverage = float(layout["attribution"]["coverage"])
    layout = dict(layout)
    layout["attribution"] = dict(layout["attribution"])
    layout["attribution"]["matrix"] = deepcopy(layout["attribution"]["matrix"])

    base_date = date(2025, 1, 6)
    products_rt: dict[str, ProductRuntime] = {}
    for p in layout["products"]:
        products_rt[p["id"]] = ProductRuntime(
            inventory=dict(p["sizes"]), price=p["price"], target_inventory=dict(p["sizes"])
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
        # Coverage observed at planning time reflects the latest completed week.
        coverage = base_coverage
        for cause in active_causes:
            sp = cause.get("sim_params") or {}
            if "coverage_mult" in sp and cause_is_active(sp, max(w - 1, 0)):
                coverage *= float(sp["coverage_mult"])
        layout["attribution"] = {
            **layout["attribution"],
            "coverage": min(max(coverage, 0.0), 1.0),
        }
        state_snapshot = build_state_snapshot(layout, history, runtime, w, base_date)
        decision = policy_fn(state_snapshot, w)
        decisions.append(decision)

        spend = {a["ad_set_id"]: float(a["budget"]) for a in decision.get("allocations", [])}
        discounts = {d["product_id"]: float(d["discount"]) for d in decision.get("discounts", [])}
        rotations = {
            r["ad_set_id"]: list(r["product_ids"]) for r in decision.get("rotations", [])
        }

        rows, kpis, runtime = simulate_week(
            crn, w, layout, true_params, runtime, config, spend, discounts, rotations, active_causes
        )
        history.extend(rows)
        weekly_kpis.append(kpis)

    return {
        "history": history,
        "weekly_kpis": weekly_kpis,
        "decisions": decisions,
        "total_profit": sum(k["profit"] for k in weekly_kpis),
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
    # History rows are per product, so use the budgets actually applied.
    spend_last.update(runtime.prev_budgets)

    ad_sets = []
    for group in layout["ad_sets"]:
        ad_sets.append(
            {
                **group,
                "spend_last_week": spend_last.get(group["id"], group.get("spend_last_week", 0.0)),
            }
        )

    products = []
    for product in layout["products"]:
        runtime_product = runtime.products[product["id"]]
        products.append({**product, "sizes": dict(runtime_product.inventory)})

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
