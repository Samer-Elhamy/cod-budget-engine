"""Generate demo store state by simulating history with a neutral policy."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from contracts import validate
from sim.config import SimConfig, default_store_layout, default_true_params
from sim.engine import run_simulation


def _equal_split_policy(state: dict[str, Any], week_idx: int) -> dict[str, Any]:
    ad_sets = [g for g in state["ad_sets"] if g["status"] == "active"]
    n = max(len(ad_sets), 1)
    b = state["budget_weekly"] / n
    return {
        "store_id": state["store_id"],
        "week_start": state["week_start"],
        "engine": "a",
        "allocations": [
            {
                "ad_set_id": g["id"],
                "budget": b,
                "prev_budget": g.get("spend_last_week", b),
                "change_pct": 0.0,
                "reason_ar": "توزيع متساوٍ للتجريب",
                "reason_code": "demo_equal",
            }
            for g in ad_sets
        ],
        "discounts": [
            {"product_id": p["id"], "discount": 0.0, "reason_ar": "بدون خصم"}
            for p in state["products"]
        ],
        "rotations": [],
        "expected": {
            "profit": 0.0,
            "cash_collected": 0.0,
            "refusal_rate": 0.0,
            "stockouts_avoided": 0.0,
            "spend": state["budget_weekly"],
        },
        "validator": {"passed": True, "violations": []},
        "fallback": {"aggregate_mode": False},
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def demo_store(seed: int = 42, weeks: int = 12, write_seed: bool = False) -> dict[str, Any]:
    """Run simulator and return terminal state dict valid against ``state`` schema.

    The checked-in demo seed is written only when ``write_seed`` is true, so tests
    that simulate a shorter history cannot shrink ``sim/seed_demo.json``.
    """
    layout = default_store_layout()
    config = SimConfig(seed=seed, weeks=weeks)
    result = run_simulation(
        _equal_split_policy,
        seed=seed,
        weeks=weeks,
        config=config,
        layout=layout,
        true_params=default_true_params(),
    )
    runtime = result["final_runtime"]
    history = result["history"]
    snap = {
        "store_id": layout["store_id"],
        "week_start": history[-1]["week_start"] if history else "2025-01-06",
        "budget_weekly": layout["budget_weekly"],
        "cash_available": round(runtime.cash, 2),
        "currency": "EGP",
        "ad_sets": [
            {
                **g,
                "spend_last_week": sum(
                    r["spend"]
                    for r in history
                    if r["ad_set_id"] == g["id"] and r["week_start"] == history[-1]["week_start"]
                )
                or g.get("spend_last_week", 0.0),
            }
            for g in layout["ad_sets"]
        ],
        "products": [
            {
                **p,
                "sizes": dict(runtime.products[p["id"]].inventory),
            }
            for p in layout["products"]
        ],
        "history": history,
        "attribution": layout["attribution"],
    }
    validate("state", snap)
    if write_seed:
        _write_seed_demo(snap)
    return snap


def _write_seed_demo(state: dict[str, Any]) -> None:
    path = Path(__file__).resolve().parent / "seed_demo.json"
    with path.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)