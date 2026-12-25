"""Experiment plots."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def plot_pareto(rows: list[dict], out_path: Path) -> None:
    """Profit vs cash risk (lower refusal proxy on y)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7, 5))
    for engine, color in [("a", "#888"), ("a2", "#48a"), ("milp", "#c44")]:
        eng_rows = [r for r in rows if r["engine"] == engine]
        if not eng_rows:
            continue
        x = [r["profit"] for r in eng_rows]
        y = [r["cash_collected"] for r in eng_rows]
        ax.scatter(x, y, alpha=0.6, label=engine, c=color)
    ax.set_xlabel("8-week profit (EGP)")
    ax.set_ylabel("Cash collected (EGP)")
    ax.legend()
    ax.set_title("Pareto: profit vs cash")
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def plot_factorial(summary: dict, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    engines = summary.get("engine_means", {})
    names = list(engines.keys())
    vals = [engines[k] for k in names]
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(names, vals, color=["#888", "#48a", "#c44"][: len(names)])
    ax.set_ylabel("Mean profit")
    ax.set_title("Factorial — engine means")
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)