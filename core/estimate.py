"""Bayesian parameter estimation with PyMC (optional) or scipy MAP fallback."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Any

import numpy as np

try:
    import pymc as pm

    HAS_PYMC = True
except ImportError:  # pragma: no cover
    HAS_PYMC = False

from scipy import optimize

from core.profit_model import expected_weekly_orders


CATEGORY_PRIORS: dict[str, dict[str, tuple[float, float]]] = {
    "tops": {"a": (12.0, 4.0), "eps": (1.3, 0.3)},
    "outerwear": {"a": (10.0, 3.5), "eps": (1.25, 0.25)},
    "bottoms": {"a": (11.0, 3.0), "eps": (1.35, 0.3)},
    "dresses": {"a": (9.0, 3.0), "eps": (1.4, 0.35)},
    "default": {"a": (11.0, 3.5), "eps": (1.3, 0.3)},
}


@dataclass
class ProductPosterior:
    product_id: str
    means: dict[str, float]
    samples: dict[str, np.ndarray] | None = None


def _delivery_mature_rows(state: dict[str, Any], max_delivery_days: int = 7) -> list[dict[str, Any]]:
    """History rows old enough to observe refusal (proxy: older than latest week)."""
    if not state["history"]:
        return []
    weeks = sorted({r["week_start"] for r in state["history"]})
    if len(weeks) < 2:
        return []
    mature_weeks = set(weeks[:-1])
    return [r for r in state["history"] if r["week_start"] in mature_weeks]


def _aggregate_product_weekly(state: dict[str, Any]) -> dict[str, list[tuple[float, float, int, int]]]:
    """product_id -> weekly list of (total attributed spend, orders, delivered, refused)."""
    from collections import defaultdict

    # History ``spend`` is already at product×ad_set grain; sum to product-week.
    bucket: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for r in state["history"]:
        key = (r["week_start"], r["product_id"])
        b = bucket[key]
        b[0] += float(r["spend"])
        b[1] += float(r["orders"])
        b[2] += float(r["delivered"])
        b[3] += float(r["refused"])

    agg: dict[str, list[tuple[float, float, int, int]]] = defaultdict(list)
    weeks_by_product: dict[str, list[str]] = defaultdict(list)
    for (week, pid), vals in bucket.items():
        weeks_by_product[pid].append(week)
    for pid, weeks in weeks_by_product.items():
        for week in sorted(set(weeks)):
            v = bucket[(week, pid)]
            agg[pid].append((v[0], v[1], int(v[2]), int(v[3])))
    return agg


def estimate_products(
    state: dict[str, Any],
    draws: int = 200,
    tune: int = 200,
    chains: int = 1,
    target_accept: float = 0.9,
) -> dict[str, ProductPosterior]:
    """Estimate per-product parameters from state history."""
    mature = _delivery_mature_rows(state)
    weekly = _aggregate_product_weekly({**state, "history": mature or state["history"]})
    out: dict[str, ProductPosterior] = {}

    for p in state["products"]:
        pid = p["id"]
        cat = p.get("category", "default")
        prior_a = CATEGORY_PRIORS.get(cat, CATEGORY_PRIORS["default"])["a"]
        prior_eps = CATEGORY_PRIORS.get(cat, CATEGORY_PRIORS["default"])["eps"]
        rows = weekly.get(pid, [])
        if len(rows) < 2:
            out[pid] = ProductPosterior(
                product_id=pid,
                means={
                    "a": prior_a[0],
                    "b": 3.0,
                    "kappa": 800.0,
                    "lam": 0.55,
                    "r0": 0.12,
                    "rho": 0.15,
                    "kappa_r": 1000.0,
                    "eps": prior_eps[0],
                },
            )
            continue

        xs = np.array([t[0] for t in rows], dtype=float)
        orders = np.array([t[1] for t in rows], dtype=float)
        delivered = np.array([t[2] for t in rows], dtype=float)
        refused = np.array([t[3] for t in rows], dtype=float)
        total_ord = np.maximum(delivered + refused, 1.0)
        refuse_obs = refused / total_ord

        if HAS_PYMC and len(rows) >= 4 and not os.environ.get("COD_ENGINE_ESTIMATE_FAST"):
            try:
                post = _estimate_pymc(pid, xs, orders, refuse_obs, prior_a, prior_eps, draws, tune, chains)
                out[pid] = post
                continue
            except Exception:
                pass

        means = _estimate_scipy_map(xs, orders, refuse_obs, prior_a, prior_eps)
        out[pid] = ProductPosterior(product_id=pid, means=means, samples=None)

    return out


def _estimate_scipy_map(
    xs: np.ndarray,
    orders: np.ndarray,
    refuse_obs: np.ndarray,
    prior_a: tuple[float, float],
    prior_eps: tuple[float, float],
) -> dict[str, float]:
    def loss(theta: np.ndarray) -> float:
        a, b, log_kappa, r0, rho, log_kappa_r, eps = theta
        kappa = math.exp(log_kappa)
        kappa_r = math.exp(log_kappa_r)
        lam_guess = 0.55
        pred_orders = np.array(
            [
                expected_weekly_orders(
                    float(x),
                    {
                        "a": a,
                        "b": b,
                        "kappa": kappa,
                        "lam": lam_guess,
                        "eps": eps,
                        "r0": r0,
                        "rho": rho,
                        "kappa_r": kappa_r,
                    },
                )
                for x in xs
            ],
            dtype=float,
        )
        refuse_pred = r0 + rho * (1.0 - np.exp(-xs / max(kappa_r, 1e-3)))
        refuse_pred = np.clip(refuse_pred, 0.01, 0.95)
        ll = np.sum((orders - pred_orders) ** 2) + np.sum((refuse_obs - refuse_pred) ** 2) * 20
        prior = ((a - prior_a[0]) / prior_a[1]) ** 2 + ((eps - prior_eps[0]) / prior_eps[1]) ** 2
        return float(ll + prior)

    x0 = np.array([prior_a[0], 3.0, math.log(800), 0.12, 0.15, math.log(1000), prior_eps[0]])
    bounds = [
        (1.0, 40.0),
        (0.5, 20.0),
        (math.log(100), math.log(5000)),
        (0.02, 0.4),
        (0.01, 0.5),
        (math.log(100), math.log(5000)),
        (0.8, 2.5),
    ]
    res = optimize.minimize(loss, x0, method="L-BFGS-B", bounds=bounds)
    a, b, log_kappa, r0, rho, log_kappa_r, eps = res.x
    return {
        "a": float(a),
        "b": float(b),
        "kappa": float(math.exp(log_kappa)),
        "lam": 0.55,
        "r0": float(r0),
        "rho": float(rho),
        "kappa_r": float(math.exp(log_kappa_r)),
        "eps": float(eps),
    }


def _estimate_pymc(
    pid: str,
    xs: np.ndarray,
    orders: np.ndarray,
    refuse_obs: np.ndarray,
    prior_a: tuple[float, float],
    prior_eps: tuple[float, float],
    draws: int,
    tune: int,
    chains: int,
) -> ProductPosterior:
    with pm.Model() as model:
        a = pm.Normal("a", mu=prior_a[0], sigma=prior_a[1])
        b = pm.HalfNormal("b", sigma=5.0)
        kappa = pm.Lognormal("kappa", mu=math.log(800), sigma=0.5)
        r0 = pm.Beta("r0", alpha=2, beta=12)
        rho = pm.HalfNormal("rho", sigma=0.3)
        kappa_r = pm.Lognormal("kappa_r", mu=math.log(1000), sigma=0.5)
        eps = pm.Normal("eps", mu=prior_eps[0], sigma=prior_eps[1])

        sat = 1.0 - pm.math.exp(-xs / kappa)
        mu_orders = b + a * sat
        pm.Normal("orders_obs", mu=mu_orders, sigma=pm.math.maximum(mu_orders * 0.2, 1.0), observed=orders)

        refuse_pred = r0 + rho * (1.0 - pm.math.exp(-xs / kappa_r))
        refuse_pred = pm.math.clip(refuse_pred, 0.01, 0.95)
        pm.Normal("refuse_obs", mu=refuse_pred, sigma=0.05, observed=refuse_obs)

        idata = pm.sample(
            draws=draws,
            tune=tune,
            chains=chains,
            progressbar=False,
            compute_convergence_checks=False,
        )

    post = idata.posterior
    means = {v: float(post[v].mean().values) for v in ("a", "b", "kappa", "r0", "rho", "kappa_r", "eps")}
    means["lam"] = 0.55
    samples = {v: post[v].values.flatten() for v in means if v != "lam"}
    return ProductPosterior(product_id=pid, means=means, samples=samples)


def estimates_dict(posteriors: dict[str, ProductPosterior]) -> dict[str, dict[str, float]]:
    return {pid: p.means for pid, p in posteriors.items()}