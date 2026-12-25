"""Experiment statistics: bootstrap CI and Bretz graphical procedure."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np


def paired_bootstrap_ci(
    a: Sequence[float],
    b: Sequence[float],
    n_boot: int = 2000,
    alpha: float = 0.05,
    seed: int = 0,
) -> dict[str, float]:
    """Bootstrap CI for mean(a - b) (paired)."""
    a_arr = np.asarray(a, dtype=float)
    b_arr = np.asarray(b, dtype=float)
    diffs = a_arr - b_arr
    mean_diff = float(np.mean(diffs))
    rng = np.random.default_rng(seed)
    n = len(diffs)
    boots = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        boots.append(float(np.mean(diffs[idx])))
    lo = float(np.percentile(boots, 100 * alpha / 2))
    hi = float(np.percentile(boots, 100 * (1 - alpha / 2)))
    return {"mean_diff": mean_diff, "ci_low": lo, "ci_high": hi}


@dataclass
class BretzResult:
    rejected: dict[str, bool]
    adjusted_alpha: dict[str, float]


def bretz_graphical_two_test(
    p_values: dict[str, float],
    alpha: float = 0.05,
) -> BretzResult:
    """Simple Bretz-style graphical procedure for two tests (B vs A, B vs A2)."""
    names = sorted(p_values.keys())
    rejected: dict[str, bool] = {k: False for k in names}
    adjusted: dict[str, float] = {k: alpha for k in names}
    if len(names) != 2:
        for k, p in p_values.items():
            rejected[k] = p < alpha
            adjusted[k] = alpha
        return BretzResult(rejected=rejected, adjusted_alpha=adjusted)
    k1, k2 = names
    p1, p2 = p_values[k1], p_values[k2]
    if p1 <= alpha / 2:
        rejected[k1] = True
        adjusted[k1] = alpha / 2
        if p2 <= alpha:
            rejected[k2] = True
            adjusted[k2] = alpha
    elif p2 <= alpha / 2:
        rejected[k2] = True
        adjusted[k2] = alpha / 2
        if p1 <= alpha:
            rejected[k1] = True
            adjusted[k1] = alpha
    return BretzResult(rejected=rejected, adjusted_alpha=adjusted)


def one_sided_non_inferiority(
    b_vals: Sequence[float],
    ref_vals: Sequence[float],
    margin: float,
) -> dict[str, float]:
    """Test H0: mean(b - ref) <= -margin vs H1: > -margin (normal approx)."""
    diff = np.asarray(b_vals, dtype=float) - np.asarray(ref_vals, dtype=float)
    mean_d = float(np.mean(diff))
    se = float(np.std(diff, ddof=1) / max(len(diff) ** 0.5, 1))
    if se < 1e-12:
        p = 0.0 if mean_d > -margin else 1.0
    else:
        z = (mean_d + margin) / se
        from scipy import stats

        p = float(1 - stats.norm.cdf(z))
    return {"mean_diff": mean_d, "margin": margin, "p_value": p, "non_inferior": mean_d > -margin}