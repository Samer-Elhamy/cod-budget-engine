from __future__ import annotations

import os
import subprocess
import sys

from contracts import validate
from sim import demo_store
from sim.config import SimConfig, default_store_layout, default_true_params
from sim.engine import run_simulation


def test_demo_store_validates():
    state = demo_store(seed=99, weeks=4)
    validate("state", state)
    assert state["currency"] == "EGP"
    assert len(state["history"]) > 0


def test_run_simulation_crn_deterministic():
    def policy(state, week_idx):
        return {
            "allocations": [
                {"ad_set_id": ad_set["id"], "budget": 1200.0}
                for ad_set in state["ad_sets"]
            ],
            "discounts": [],
            "rotations": [],
        }

    first = run_simulation(policy, seed=7, weeks=3, config=SimConfig(seed=7, weeks=3))
    second = run_simulation(policy, seed=7, weeks=3, config=SimConfig(seed=7, weeks=3))
    assert first["total_profit"] == second["total_profit"]
    assert first["history"] == second["history"]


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

    result_a = run_simulation(
        policy, seed=31, weeks=3, config=SimConfig(seed=31, weeks=3),
        layout=layout_a, true_params=default_true_params(),
    )
    result_b = run_simulation(
        policy, seed=31, weeks=3, config=SimConfig(seed=31, weeks=3),
        layout=layout_b, true_params=default_true_params(),
    )
    assert result_a["weekly_kpis"] == result_b["weekly_kpis"]
    assert result_a["history"] == result_b["history"]


def test_daily_order_lambda_is_not_divided_by_week_length():
    from datetime import date

    from sim.engine import ProductRuntime, SimState, simulate_week

    observed_lambdas = []

    class FakeRng:
        def poisson(self, lam):
            observed_lambdas.append(lam)
            return 0

    class FakeCRN:
        def stream(self, *keys):
            return FakeRng()

    layout = {
        "attribution": {"matrix": {"ad-1": {"product-1": 1.0}}},
        "products": [{
            "id": "product-1",
            "price": 100.0,
            "unit_cost": 20.0,
            "ship_cost": 10.0,
            "refusal_cost": 5.0,
            "cod_fee_rate": 0.02,
            "size_weights": {"M": 1.0},
            "core_sizes": ["M"],
        }],
        "ad_sets": [{"id": "ad-1", "product_ids": ["product-1"]}],
    }
    runtime = SimState(
        week_start=date(2025, 1, 6),
        cash=0.0,
        products={"product-1": ProductRuntime(inventory={"M": 10}, price=100.0)},
    )
    config = SimConfig(
        days_per_week=7,
        ctr=0.0,
        cvr_base=0.0,
        learning_phase_change_threshold=10.0,
    )
    simulate_week(
        FakeCRN(), 0, layout,
        {"product-1": {"a": 0.0, "b": 10.0, "kappa": 1.0, "lam": 0.0,
                       "r0": 0.0, "rho": 0.0, "kappa_r": 1.0, "eps": 1.0}},
        runtime, config, {"ad-1": 700.0}, {},
    )
    # demand=10/day, orders_float=0.1*10=1.0; the old extra /7 yielded 1/7.
    assert observed_lambdas == [1.0] * 7
