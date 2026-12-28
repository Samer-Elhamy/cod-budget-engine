"""Bayesian parameter estimation with PyMC (optional) or scipy MAP fallback."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np

try:
    import pymc as pm

    HAS_PYMC = True
except ImportError:  # pragma: no cover
    HAS_PYMC = False

from scipy import optimize


RETURN_PRIOR_ALPHA = 0.8
RETURN_PRIOR_BETA = 19.2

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


def _delivery_mature_rows(
    state: dict[str, Any], max_delivery_days: int = 14
) -> list[dict[str, Any]]:
    """Return weeks old enough to observe the full delivery/return window."""
    if not state["history"]:
        return []
    weeks = sorted({str(row["week_start"]) for row in state["history"]})
    try:
        latest_week = max(date.fromisoformat(week[:10]) for week in weeks)
        cutoff = latest_week - timedelta(days=max_delivery_days)
    except ValueError:
        # Invalid dates are rejected by the state contract; fail closed here too.
        return []
    mature_weeks = {
        week for week in weeks
        if date.fromisoformat(week[:10]) <= cutoff
    }
    return [row for row in state["history"] if str(row["week_start"]) in mature_weeks]


def _aggregate_product_weekly(
    state: dict[str, Any],
) -> dict[str, list[tuple[float, float, int, int, int]]]:
    """product_id -> (attributed spend, orders, delivered, refused, returned)."""
    # History rows already hold spend attributed to each product/ad-set pair.
    # Applying attribution here again would double-discount mixed ad-set spend.
    agg: dict[str, list[tuple[float, float, int, int, int]]] = {}
    for r in state["history"]:
        pid = r["product_id"]
        x_tilde = float(r["spend"])
        agg.setdefault(pid, []).append(
            (
                x_tilde,
                float(r["orders"]),
                int(r["delivered"]),
                int(r["refused"]),
                int(r.get("returned", 0)),
            )
        )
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
    mature_weekly = _aggregate_product_weekly({**state, "history": mature})
    out: dict[str, ProductPosterior] = {}

    for p in state["products"]:
        pid = p["id"]
        cat = p.get("category", "default")
        prior_a = CATEGORY_PRIORS.get(cat, CATEGORY_PRIORS["default"])["a"]
        prior_eps = CATEGORY_PRIORS.get(cat, CATEGORY_PRIORS["default"])["eps"]
        rows = weekly.get(pid, [])
        mature_rows = mature_weekly.get(pid, [])
        delivered_total = sum(row[2] for row in mature_rows)
        returned_total = sum(row[4] for row in mature_rows)
        return_rate = (
            (returned_total + RETURN_PRIOR_ALPHA)
            / (delivered_total + RETURN_PRIOR_ALPHA + RETURN_PRIOR_BETA)
        )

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
                    "return_rate": float(return_rate),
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
                post.means["return_rate"] = float(return_rate)
                out[pid] = post
                continue
            except Exception:
                pass

        means = _estimate_scipy_map(xs, orders, refuse_obs, prior_a, prior_eps)
        means["return_rate"] = float(return_rate)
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
        pred_orders = b + a * (1.0 - np.exp(-xs / max(kappa, 1e-3)))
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