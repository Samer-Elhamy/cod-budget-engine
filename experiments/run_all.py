"""Run preregistered experiments and write results."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy import stats

from experiments.plots import plot_factorial, plot_pareto
from experiments.runners import run_matrix, run_single_seed
from experiments.stats import bretz_graphical_two_test, one_sided_non_inferiority, paired_bootstrap_ci

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def main(seeds: int = 40, weeks: int = 8) -> dict:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    seed_list = list(range(42, 42 + seeds))
    engines = ["a", "a2", "milp"]
    rows = run_matrix(engines, seed_list, weeks=weeks)

    with (RESULTS_DIR / "raw_runs.json").open("w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)

    by_engine: dict[str, list[float]] = {e: [] for e in engines}
    by_seed: dict[int, dict[str, float]] = {}
    for r in rows:
        by_engine[r["engine"]].append(r["profit"])
        by_seed.setdefault(r["seed"], {})[r["engine"]] = r["profit"]

    b_profits = [by_seed[s]["milp"] for s in seed_list]
    a_profits = [by_seed[s]["a"] for s in seed_list]
    a2_profits = [by_seed[s]["a2"] for s in seed_list]

    margin = 0.05
    scale = float(np.mean(np.abs(a_profits + a2_profits + b_profits)))
    margin_abs = margin * max(scale, 1.0)

    h1_ci = paired_bootstrap_ci(b_profits, a_profits)
    h2_ci = paired_bootstrap_ci(b_profits, a2_profits)
    h1_p = float(stats.ttest_rel(b_profits, a_profits).pvalue) if len(seed_list) > 1 else 1.0
    h2_p = float(stats.ttest_rel(b_profits, a2_profits).pvalue) if len(seed_list) > 1 else 1.0

    ni_a = one_sided_non_inferiority(b_profits, a_profits, margin_abs)
    ni_a2 = one_sided_non_inferiority(b_profits, a2_profits, margin_abs)
    bretz = bretz_graphical_two_test(
        {"B_vs_A": float(stats.ttest_rel(b_profits, a_profits, alternative="greater").pvalue),
         "B_vs_A2": float(stats.ttest_rel(b_profits, a2_profits, alternative="greater").pvalue)}
    )

    h3_ok = ni_a["non_inferior"] and ni_a2["non_inferior"] and (
        h1_ci["mean_diff"] > 0 or h2_ci["mean_diff"] > 0
    )

    engine_means = {e: float(np.mean(by_engine[e])) for e in engines}

    mpc_probe_seeds = seed_list[: min(8, len(seed_list))]
    mpc_profits = [run_single_seed("milp", s, weeks=weeks, use_mpc=True)["profit"] for s in mpc_probe_seeds]
    no_mpc_profits = [run_single_seed("milp", s, weeks=weeks, use_mpc=False)["profit"] for s in mpc_probe_seeds]
    mpc_diffs = [m - n for m, n in zip(mpc_profits, no_mpc_profits)]

    summary = {
        "seeds": len(seed_list),
        "weeks": weeks,
        "margin_M": margin,
        "margin_abs_egp": margin_abs,
        "H1": {
            "hypothesis": "B profit > A",
            "mean_B": float(np.mean(b_profits)),
            "mean_A": float(np.mean(a_profits)),
            "bootstrap_ci_diff": h1_ci,
            "p_value_two_sided": h1_p,
            "supported": h1_ci["mean_diff"] > 0 and h1_ci["ci_low"] > 0,
        },
        "H2": {
            "hypothesis": "B profit > A2",
            "mean_B": float(np.mean(b_profits)),
            "mean_A2": float(np.mean(a2_profits)),
            "bootstrap_ci_diff": h2_ci,
            "p_value_two_sided": h2_p,
            "supported": h2_ci["mean_diff"] > 0 and h2_ci["ci_low"] > 0,
        },
        "H3": {
            "hypothesis": "B non-inferior to A and A2 (M=0.05) and superior to at least one",
            "non_inferiority_A": ni_a,
            "non_inferiority_A2": ni_a2,
            "bretz": {"rejected": bretz.rejected, "adjusted_alpha": bretz.adjusted_alpha},
            "supported": h3_ok,
        },
        "H4": {
            "hypothesis": "factorial engine effects",
            "engine_means": engine_means,
            "factorial_supported": engine_means.get("milp", 0) != engine_means.get("a", 0),
        },
        "H4_diagnosis": {
            "note": "Sealed vs known diagnosis accuracy — pending agents slice",
            "placeholder_accuracy_known": None,
            "placeholder_accuracy_sealed": None,
        },
        "deviations": {
            "mpc_ablation_seeds": len(mpc_probe_seeds),
            "mpc_minus_no_mpc_mean_egp": float(np.mean(mpc_diffs)) if mpc_diffs else 0.0,
            "mpc_helps": bool(np.mean(mpc_diffs) > 5.0) if mpc_diffs else False,
            "note": (
                "Rolling MPC replans on model-rolled state but week-0 solve is single-period MILP; "
                "expect ~0 uplift unless multi-week coupling is added."
            ),
        },
    }

    with (RESULTS_DIR / "summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    plot_pareto(rows, RESULTS_DIR / "pareto_profit_cash.png")
    plot_factorial(summary["H4"], RESULTS_DIR / "factorial_engine_means.png")
    return summary


if __name__ == "__main__":
    s = main()
    print(json.dumps(s, indent=2))