"""Bayesian parameter estimation with PyMC (optional) or scipy MAP fallback."""

from __future__ import annotations

import logging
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


# Priors use the weekly time step: ``a``/``b`` in orders per week, ``kappa``
# in EGP of weekly adstock, ``kappa_r`` in EGP per week.
CATEGORY_PRIORS: dict[str, dict[str, tuple[float, float]]] = {
    "tops": {"a": (75.0, 25.0), "eps": (1.3, 0.3)},
    "outerwear": {"a": (60.0, 20.0), "eps": (1.25, 0.25)},
    "bottoms": {"a": (65.0, 20.0), "eps": (1.35, 0.3)},
    "dresses": {"a": (55.0, 20.0), "eps": (1.4, 0.35)},
    "default": {"a": (65.0, 20.0), "eps": (1.3, 0.3)},
}

PRIOR_B = 8.0
PRIOR_KAPPA = 6000.0
PRIOR_LAM = 0.3
PRIOR_R0 = 0.14
PRIOR_RHO = 0.10
PRIOR_KAPPA_R = 5000.0
# Post-delivery return rate: prior mean and its weight in pseudo-deliveries.
PRIOR_Q = 0.04
PRIOR_Q_STRENGTH = 50.0
# Weeks excluded from the return rate (14-day return window).
RETURN_IMMATURE_WEEKS = 2

logger = logging.getLogger(__name__)


def weekly_adstock(xs: np.ndarray, lam: float = PRIOR_LAM) -> np.ndarray:
    """A_t = x_t + lam * A_{t-1}, warm-started at the first week's steady state."""
    out = np.zeros(len(xs), dtype=float)
    for t, x in enumerate(xs):
        out[t] = x / (1.0 - lam) if t == 0 else x + lam * out[t - 1]
    return out


@dataclass
class ProductPosterior:
    product_id: str
    means: dict[str, float]
    samples: dict[str, np.ndarray] | None = None
    # "pymc" | "map" | "prior" | "map_unconverged" | "map_after_pymc_error"
    method: str = "prior"
    n_weeks: int = 0


def _return_rate(state: dict[str, Any], pid: str) -> float:
    """Return rate from weeks whose return window has closed, shrunk to the prior."""
    weeks = sorted({r["week_start"] for r in state["history"]})
    closed = set(weeks[:-RETURN_IMMATURE_WEEKS])
    rows = [r for r in state["history"] if r["product_id"] == pid and r["week_start"] in closed]
    delivered = max(0, sum(int(r.get("delivered", 0)) for r in rows))
    # Legacy snapshots may contain return-to-sender rows outside delivered.
    # Enforce the contract that post-delivery returns are a subset of delivered.
    returned = min(delivered, max(0, sum(int(r.get("returned", 0)) for r in rows)))
    rate = (returned + PRIOR_Q * PRIOR_Q_STRENGTH) / (delivered + PRIOR_Q_STRENGTH)
    return min(max(rate, 0.0), 1.0)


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
    """product_id -> list of (x_tilde, orders, delivered, refused)."""
    # Row spend is already attributed to the product; sum rows per week.
    totals: dict[tuple[str, str], list[float]] = {}
    for r in sorted(state["history"], key=lambda row: row["week_start"]):
        t = totals.setdefault((r["product_id"], r["week_start"]), [0.0, 0.0, 0, 0])
        t[0] += float(r["spend"])
        t[1] += float(r["orders"])
        t[2] += int(r["delivered"])
        t[3] += int(r["refused"])
    agg: dict[str, list[tuple[float, float, int, int]]] = {}
    for (pid, _), t in totals.items():
        agg.setdefault(pid, []).append((t[0], t[1], int(t[2]), int(t[3])))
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
    weekly = _aggregate_product_weekly({**state, "history": mature})
    out: dict[str, ProductPosterior] = {}

    for p in state["products"]:
        pid = p["id"]
        cat = p.get("category", "default")
        prior_a = CATEGORY_PRIORS.get(cat, CATEGORY_PRIORS["default"])["a"]
        prior_eps = CATEGORY_PRIORS.get(cat, CATEGORY_PRIORS["default"])["eps"]
        rows = weekly.get(pid, [])
        q = _return_rate(state, pid)
        # Weeks with no resolved outcome say nothing about refusal.
        if sum(1 for t in rows if t[2] + t[3] > 0) < 2:
            out[pid] = ProductPosterior(
                product_id=pid,
                means={
                    "a": prior_a[0],
                    "b": PRIOR_B,
                    "kappa": PRIOR_KAPPA,
                    "lam": PRIOR_LAM,
                    "r0": PRIOR_R0,
                    "rho": PRIOR_RHO,
                    "kappa_r": PRIOR_KAPPA_R,
                    "eps": prior_eps[0],
                    "q": q,
                },
                n_weeks=len(rows),
            )
            continue

        xs = np.array([t[0] for t in rows], dtype=float)
        orders = np.array([t[1] for t in rows], dtype=float)
        delivered = np.array([t[2] for t in rows], dtype=float)
        refused = np.array([t[3] for t in rows], dtype=float)
        resolved = delivered + refused
        refuse_obs = np.where(resolved > 0, refused / np.maximum(resolved, 1.0), np.nan)
        pymc_failed = False

        if HAS_PYMC and len(rows) >= 4 and not os.environ.get("COD_ENGINE_ESTIMATE_FAST"):
            try:
                post = _estimate_pymc(pid, xs, orders, refuse_obs, prior_a, prior_eps, draws, tune, chains)
                post.means["q"] = q
                post.method, post.n_weeks = "pymc", len(rows)
                out[pid] = post
                continue
            except Exception:
                pymc_failed = True
                logger.warning("PyMC failed for %s; using MAP fallback", pid, exc_info=True)

        means, converged = _estimate_scipy_map(xs, orders, refuse_obs, prior_a, prior_eps)
        means["q"] = q
        method = "map_after_pymc_error" if pymc_failed else ("map" if converged else "map_unconverged")
        out[pid] = ProductPosterior(product_id=pid, means=means, method=method, n_weeks=len(rows))

    return out


def _estimate_scipy_map(
    xs: np.ndarray,
    orders: np.ndarray,
    refuse_obs: np.ndarray,
    prior_a: tuple[float, float],
    prior_eps: tuple[float, float],
) -> tuple[dict[str, float], bool]:
    stock = weekly_adstock(xs)
    scale = max(float(np.mean(orders)), 1.0)

    def loss(theta: np.ndarray) -> float:
        a, b, log_kappa, r0, rho, log_kappa_r, eps = theta
        kappa = math.exp(log_kappa)
        kappa_r = math.exp(log_kappa_r)
        pred_orders = b + a * (1.0 - np.exp(-stock / max(kappa, 1e-3)))
        refuse_pred = r0 + rho * (1.0 - np.exp(-xs / max(kappa_r, 1e-3)))
        refuse_pred = np.clip(refuse_pred, 0.01, 0.95)
        ll = np.sum((orders - pred_orders) ** 2) / scale + np.nansum(((refuse_obs - refuse_pred) / 0.07) ** 2)
        prior = (
            ((a - prior_a[0]) / prior_a[1]) ** 2
            + ((b - PRIOR_B) / 6.0) ** 2
            + ((log_kappa - math.log(PRIOR_KAPPA)) / 0.5) ** 2
            + ((r0 - PRIOR_R0) / 0.08) ** 2
            + ((rho - PRIOR_RHO) / 0.08) ** 2
            + ((log_kappa_r - math.log(PRIOR_KAPPA_R)) / 0.5) ** 2
            + ((eps - prior_eps[0]) / prior_eps[1]) ** 2
        )
        return float(ll + prior)

    x0 = np.array(
        [prior_a[0], PRIOR_B, math.log(PRIOR_KAPPA), PRIOR_R0, PRIOR_RHO, math.log(PRIOR_KAPPA_R), prior_eps[0]]
    )
    upper = max(400.0, 5.0 * scale)
    bounds = [
        (1.0, upper),
        (0.5, upper),
        (math.log(300), math.log(100_000)),
        (0.02, 0.6),
        (0.01, 0.5),
        (math.log(300), math.log(100_000)),
        (0.8, 2.5),
    ]
    res = optimize.minimize(loss, x0, method="L-BFGS-B", bounds=bounds)
    a, b, log_kappa, r0, rho, log_kappa_r, eps = res.x
    means = {
        "a": float(a),
        "b": float(b),
        "kappa": float(math.exp(log_kappa)),
        "lam": PRIOR_LAM,
        "r0": float(r0),
        "rho": float(rho),
        "kappa_r": float(math.exp(log_kappa_r)),
        "eps": float(eps),
    }
    return means, bool(res.success)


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
    stock = weekly_adstock(xs)
    with pm.Model() as model:
        a = pm.TruncatedNormal("a", mu=prior_a[0], sigma=prior_a[1], lower=0.0)
        b = pm.HalfNormal("b", sigma=PRIOR_B * 1.5)
        kappa = pm.Lognormal("kappa", mu=math.log(PRIOR_KAPPA), sigma=0.5)
        r0 = pm.Beta("r0", alpha=2, beta=12)
        rho = pm.HalfNormal("rho", sigma=0.15)
        kappa_r = pm.Lognormal("kappa_r", mu=math.log(PRIOR_KAPPA_R), sigma=0.5)
        eps = pm.Normal("eps", mu=prior_eps[0], sigma=prior_eps[1])

        sat = 1.0 - pm.math.exp(-stock / kappa)
        mu_orders = b + a * sat
        pm.Normal("orders_obs", mu=mu_orders, sigma=pm.math.maximum(mu_orders * 0.2, 1.0), observed=orders)

        refuse_pred = r0 + rho * (1.0 - pm.math.exp(-xs / kappa_r))
        refuse_pred = pm.math.clip(refuse_pred, 0.01, 0.95)
        seen = np.flatnonzero(~np.isnan(refuse_obs))
        pm.Normal("refuse_obs", mu=refuse_pred[seen], sigma=0.07, observed=refuse_obs[seen])

        idata = pm.sample(
            draws=draws,
            tune=tune,
            chains=chains,
            # PyMC's default is cpu_count // 2, which is 0 on a 1-CPU machine.
            cores=1,
            progressbar=False,
            compute_convergence_checks=False,
        )

    post = idata.posterior
    means = {v: float(post[v].mean().values) for v in ("a", "b", "kappa", "r0", "rho", "kappa_r", "eps")}
    means["lam"] = PRIOR_LAM
    samples = {v: post[v].values.flatten() for v in means if v != "lam"}
    return ProductPosterior(product_id=pid, means=means, samples=samples)


def estimates_dict(posteriors: dict[str, ProductPosterior]) -> dict[str, dict[str, float]]:
    return {pid: p.means for pid, p in posteriors.items()}