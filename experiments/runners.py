"""Experiment runners for policies A, A2, B."""

from __future__ import annotations

import os

os.environ.setdefault("COD_ENGINE_ESTIMATE_FAST", "1")

from typing import Any, Callable

from core.engine import plan_week
from sim.config import SimConfig
from sim.runner import run_policy


def _policy_from_engine(
    engine: str, use_mpc: bool = False
) -> Callable[[dict[str, Any], int], dict[str, Any]]:
    def policy(state: dict[str, Any], week_idx: int) -> dict[str, Any]:
        return plan_week(state, engine=engine, use_mpc=use_mpc and engine == "milp")

    return policy


def run_single_seed(
    engine: str, seed: int, weeks: int = 8, use_mpc: bool = False
) -> dict[str, Any]:
    policy = _policy_from_engine(engine, use_mpc=use_mpc)
    result = run_policy(policy, seed=seed, weeks=weeks, config=SimConfig(seed=seed, weeks=weeks))
    profit = sum(k["profit"] for k in result["weekly_kpis"])
    cash = sum(k["cash_collected"] for k in result["weekly_kpis"])
    spend = sum(k["spend"] for k in result["weekly_kpis"])
    refusal = (
        sum(k["refusal_rate"] for k in result["weekly_kpis"]) / max(len(result["weekly_kpis"]), 1)
    )
    return {
        "seed": seed,
        "engine": engine,
        "weeks": weeks,
        "profit": float(profit),
        "cash_collected": float(cash),
        "spend": float(spend),
        "refusal_rate_mean": float(refusal),
    }


def run_matrix(
    engines: list[str],
    seeds: list[int],
    weeks: int = 8,
) -> list[dict[str, Any]]:
    rows = []
    for seed in seeds:
        for eng in engines:
            rows.append(run_single_seed(eng, seed, weeks))
    return rows