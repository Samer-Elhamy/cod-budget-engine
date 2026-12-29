from __future__ import annotations

import os
import subprocess
import sys

from sim import demo_store, run_policy
from sim.config import SimConfig
from sim.rng import CRN


def test_demo_store_validates():
    from contracts import validate

    state = demo_store(seed=99, weeks=4)
    validate("state", state)
    assert state["currency"] == "EGP"
    assert len(state["history"]) > 0


def test_run_policy_crn_deterministic():
    from core.engine import plan_week

    def policy(state, week_idx):
        return plan_week(state, engine="a2")

    first = run_policy(policy, seed=7, weeks=3, config=SimConfig(seed=7, weeks=3))
    second = run_policy(policy, seed=7, weeks=3, config=SimConfig(seed=7, weeks=3))
    assert first["total_profit"] == second["total_profit"]


def test_crn_stream_is_stable_across_python_hash_seeds():
    snippet = "from sim.rng import CRN; print(CRN(123).stream('day', 2, 4).integers(0, 2**31, size=5).tolist())"
    outputs = []
    for hash_seed in ("1", "987654"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed}
        outputs.append(
            subprocess.check_output([sys.executable, "-c", snippet], env=env, text=True).strip()
        )
    assert outputs[0] == outputs[1]


def test_product_iteration_order_does_not_change_simulation_results():
    from sim.config import default_store_layout

    def policy(state, week_idx):
        return {
            "allocations": [
                {"ad_set_id": ad_set["id"], "budget": 1200.0}
                for ad_set in state["ad_sets"]
            ],
            "discounts": [],
            "rotations": [],
        }

    layout_a = default_store_layout()
    layout_b = default_store_layout()
    layout_b["products"] = list(reversed(layout_b["products"]))

    result_a = run_policy(
        policy, seed=31, weeks=3, config=SimConfig(seed=31, weeks=3), layout=layout_a
    )
    result_b = run_policy(
        policy, seed=31, weeks=3, config=SimConfig(seed=31, weeks=3), layout=layout_b
    )
    assert result_a["weekly_kpis"] == result_b["weekly_kpis"]
    assert result_a["history"] == result_b["history"]
