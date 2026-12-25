"""Policy runner entrypoint."""

from __future__ import annotations

from typing import Any, Callable

from sim.config import SimConfig, default_store_layout, default_true_params
from sim.engine import PolicyFn, run_simulation

PolicyFnType = Callable[[dict[str, Any], int], dict[str, Any]]


def run_policy(
    policy_fn: PolicyFnType,
    seed: int,
    weeks: int,
    config: SimConfig | dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run *policy_fn(state, week_idx) -> decision* under CRN for *weeks*."""
    if isinstance(config, dict):
        cfg = SimConfig(**{k: v for k, v in config.items() if k in SimConfig.__dataclass_fields__})
    elif config is None:
        cfg = SimConfig(seed=seed, weeks=weeks)
    else:
        cfg = config
    return run_simulation(
        policy_fn,
        seed=seed,
        weeks=weeks,
        config=cfg,
        layout=default_store_layout(),
        true_params=default_true_params(),
    )