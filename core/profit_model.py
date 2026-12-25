"""Profit / demand proxies aligned with ``sim.engine`` for planning."""

from __future__ import annotations

import math
from typing import Any

# Media funnel (must match sim.config defaults and core.milp).
IMPRESSION_CPM_EGP = 45.0
CTR = 0.022
CVR_BASE = 0.018
CLICK_ORDER_SHARE = 0.9
DEMAND_ORDER_SHARE = 0.1
DAYS_PER_WEEK = 7
G_MAX = 2.5
SIZE_STOCKOUT_PENALTY = 0.35


def discount_multiplier(d: float, eps: float, g_max: float = G_MAX) -> float:
    if d <= 0:
        return 1.0
    return min((1.0 - d) ** (-eps), g_max)


def refusal_rate(r0: float, rho: float, kappa_r: float, weekly_spend: float) -> float:
    return float(r0 + rho * (1.0 - math.exp(-max(weekly_spend, 0.0) / max(kappa_r, 1e-6))))


def adstock_end_of_week(daily_spend: float, lam: float, adstock0: float = 0.0) -> float:
    adstock = adstock0
    for _ in range(DAYS_PER_WEEK):
        adstock = daily_spend + lam * adstock
    return adstock


def core_stockout_factor(sizes: dict[str, int], core_sizes: list[str], penalty: float) -> float:
    if not core_sizes:
        return 1.0
    if any(sizes.get(s, 0) <= 0 for s in core_sizes):
        return 1.0 - penalty
    return 1.0


def expected_weekly_orders(
    weekly_product_spend: float,
    par: dict[str, float],
    discount: float = 0.0,
    stockout_factor: float = 1.0,
) -> float:
    """Expected weekly orders for one product at given weekly attributed spend."""
    daily = weekly_product_spend / DAYS_PER_WEEK
    lam = float(par.get("lam", 0.55))
    adstock = adstock_end_of_week(daily, lam)
    a = float(par.get("a", 10.0))
    b = float(par.get("b", 3.0))
    kappa = float(par.get("kappa", 800.0))
    eps = float(par.get("eps", 1.3))
    g = discount_multiplier(discount, eps) * stockout_factor

    daily_demand = (b + a * (1.0 - math.exp(-adstock / max(kappa, 1e-6)))) * g
    imp = max(daily / max(IMPRESSION_CPM_EGP / 1000.0, 1e-6), 0.0)
    conv = imp * CTR * CVR_BASE
    daily_orders = max(DEMAND_ORDER_SHARE * daily_demand + CLICK_ORDER_SHARE * conv, 0.0)
    return daily_orders * DAYS_PER_WEEK


def unit_margin(
    weekly_product_spend: float,
    meta: dict[str, Any],
    par: dict[str, float],
    discount: float,
) -> float:
    r0 = float(par.get("r0", 0.12))
    rho = float(par.get("rho", 0.15))
    kappa_r = float(par.get("kappa_r", 1000.0))
    r_t = refusal_rate(r0, rho, kappa_r, weekly_product_spend)
    phi = float(meta["cod_fee_rate"])
    c = float(meta["unit_cost"])
    h = float(meta["ship_cost"])
    k = float(meta["refusal_cost"])
    p_eff = float(meta["price"]) * (1.0 - discount)
    return (1.0 - r_t) * (p_eff * (1.0 - phi) - c) - h - r_t * k


def product_week_profit(
    weekly_product_spend: float,
    meta: dict[str, Any],
    par: dict[str, float],
    discount: float = 0.0,
    stockout_factor: float = 1.0,
) -> float:
    orders = expected_weekly_orders(weekly_product_spend, par, discount, stockout_factor)
    margin = unit_margin(weekly_product_spend, meta, par, discount)
    return margin * orders - weekly_product_spend


def marginal_profit_per_egp(
    weekly_product_spend: float,
    meta: dict[str, Any],
    par: dict[str, float],
    discount: float = 0.0,
    stockout_factor: float = 1.0,
    bump: float = 5.0,
) -> float:
    s0 = max(weekly_product_spend, 0.0)
    p0 = product_week_profit(s0, meta, par, discount, stockout_factor)
    p1 = product_week_profit(s0 + bump, meta, par, discount, stockout_factor)
    return (p1 - p0) / bump


def adset_marginal_roi(
    adset_spend: float,
    g: dict[str, Any],
    active: list[dict[str, Any]],
    matrix: dict[str, dict[str, float]],
    est: dict[str, dict[str, float]],
    products: dict[str, dict[str, Any]],
    size_stockout_penalty: float,
) -> float:
    """Marginal profit per EGP of ad-set spend (linearization point)."""
    shares = _product_attribution_weights(g, matrix)
    if not shares:
        return 0.0
    total = 0.0
    for pid, w in shares.items():
        meta = products[pid]
        par = est.get(pid, {})
        prod_spend = adset_spend * w
        sf = core_stockout_factor(meta["sizes"], meta.get("core_sizes", []), size_stockout_penalty)
        total += w * marginal_profit_per_egp(prod_spend, meta, par, 0.0, sf)
    return total


def orders_per_egp_adset(
    adset_spend: float,
    g: dict[str, Any],
    matrix: dict[str, dict[str, float]],
    est: dict[str, dict[str, float]],
    products: dict[str, dict[str, Any]],
    size_stockout_penalty: float,
) -> dict[str, float]:
    """product_id -> expected weekly orders per 1 EGP of ad-set spend."""
    shares = _product_attribution_weights(g, matrix)
    out: dict[str, float] = {}
    for pid, w in shares.items():
        meta = products[pid]
        par = est.get(pid, {})
        prod_spend = max(adset_spend * w, 1e-6)
        sf = core_stockout_factor(meta["sizes"], meta.get("core_sizes", []), size_stockout_penalty)
        ord_w = expected_weekly_orders(prod_spend, par, 0.0, sf)
        coef = w * (ord_w / prod_spend if prod_spend > 0 else 0.0)
        out[pid] = out.get(pid, 0.0) + coef
    return out


def _product_attribution_weights(
    g: dict[str, Any], matrix: dict[str, dict[str, float]]
) -> dict[str, float]:
    row = matrix.get(g["id"], {})
    if row:
        total = sum(row.values()) or 1.0
        return {pid: float(sh) / total for pid, sh in row.items()}
    ids = g.get("product_ids", [])
    if not ids:
        return {}
    share = 1.0 / len(ids)
    return {pid: share for pid in ids}


def pick_product_discount(
    meta: dict[str, Any],
    par: dict[str, float],
    weekly_product_spend: float,
    stockout_factor: float,
    max_discount: float | None,
    no_discount: bool,
) -> tuple[float, str]:
    if no_discount:
        return 0.0, "no_discount"
    levels = [d for d in DISCOUNT_LEVELS if max_discount is None or d <= max_discount + 1e-9]
    inv = sum(meta["sizes"].values())
    orders0 = expected_weekly_orders(weekly_product_spend, par, 0.0, stockout_factor)
    weeks_cover = inv / max(orders0, 1.0)
    stale = float(meta.get("stale_value", 0.0))

    best_d = 0.0
    best_profit = product_week_profit(weekly_product_spend, meta, par, 0.0, stockout_factor)
    best_code = "no_discount"

    for d in levels:
        if d <= 0:
            continue
        profit_d = product_week_profit(weekly_product_spend, meta, par, d, stockout_factor)
        # Discount when inventory is heavy vs demand or stale value is material.
        if weeks_cover > 4.0 or (stale >= 80.0 and weeks_cover > 2.5):
            if profit_d > best_profit + 1.0:
                best_profit = profit_d
                best_d = d
                best_code = "stale_discount"
        elif profit_d > best_profit + 50.0:
            best_profit = profit_d
            best_d = d
            best_code = "stale_discount"

    return best_d, best_code


DISCOUNT_LEVELS = [0.0, 0.1, 0.2, 0.3]


def product_spend_from_adsets(
    budgets_by_adset: dict[str, float],
    active: list[dict[str, Any]],
    matrix: dict[str, dict[str, float]],
) -> dict[str, float]:
    spend: dict[str, float] = {}
    ad_lookup = {g["id"]: g for g in active}
    for g_id, amt in budgets_by_adset.items():
        g = ad_lookup.get(g_id)
        if not g:
            continue
        row = matrix.get(g_id, {})
        if row:
            total = sum(row.values()) or 1.0
            for pid, sh in row.items():
                spend[pid] = spend.get(pid, 0.0) + amt * (sh / total)
        else:
            ids = g.get("product_ids", [])
            if ids:
                share = amt / len(ids)
                for pid in ids:
                    spend[pid] = spend.get(pid, 0.0) + share
    return spend


def model_profit_for_allocation(
    product_spend: dict[str, float],
    products: dict[str, dict[str, Any]],
    est: dict[str, dict[str, float]],
    discounts: dict[str, float],
    stockout_penalty: float = SIZE_STOCKOUT_PENALTY,
) -> float:
    total = 0.0
    for pid, meta in products.items():
        par = est.get(pid, {})
        sf = core_stockout_factor(
            meta["sizes"], meta.get("core_sizes", []), stockout_penalty
        )
        disc = discounts.get(pid, 0.0)
        total += product_week_profit(
            product_spend.get(pid, 0.0), meta, par, disc, sf
        )
    return total