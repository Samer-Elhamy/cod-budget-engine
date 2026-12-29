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


def test_weekly_demand_is_split_across_days_exactly_once():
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
        {"product-1": {"a": 0.0, "b": 7.0, "kappa": 1.0, "lam": 0.0,
                       "r0": 0.0, "rho": 0.0, "kappa_r": 1.0, "eps": 1.0}},
        runtime, config, {"ad-1": 700.0}, {},
    )
    # b=7 orders per week -> 1 order per day.
    assert observed_lambdas == [1.0] * 7


def _equal_split(state, week_idx):
    n = len(state["ad_sets"])
    return {"allocations": [{"ad_set_id": g["id"], "budget": state["budget_weekly"] / n} for g in state["ad_sets"]]}


def test_realized_margin_matches_expected_margin_per_shipped_order():
    from sim.engine import realized_margin

    p, phi, c, h, k, r = 400.0, 0.02, 130.0, 50.0, 40.0, 0.2
    expected = (1 - r) * (p * (1 - phi) - c) - h - r * k
    assert abs(realized_margin(80, 20, 0, p, phi, c, h, k) - 100 * expected) < 1e-6
    # A post-delivery return reverses revenue and product cost only.
    assert abs(realized_margin(1, 0, 1, p, phi, c, h, k) + h) < 1e-9


def test_accounting_reconciles_with_history():
    layout = default_store_layout()
    meta = {p["id"]: p for p in layout["products"]}
    result = run_simulation(_equal_split, seed=5, weeks=3, config=SimConfig(active_cause_ids=["none"]))
    cash = layout["cash_available"]
    for w, kpi in enumerate(result["weekly_kpis"]):
        rows = result["history"][w * 4:(w + 1) * 4]
        profit = -kpi["spend"]
        for row in rows:
            m = meta[row["product_id"]]
            assert row["orders"] == row["delivered"] + row["refused"]
            kept = row["delivered"] - row["returned"]
            assert abs(row["revenue"] - kept * m["price"]) < 0.01
            profit += (row["revenue"] * (1 - m["cod_fee_rate"]) - kept * m["unit_cost"]
                       - row["orders"] * m["ship_cost"] - row["refused"] * m["refusal_cost"])
        assert abs(profit - kpi["profit"]) < 0.05
        assert kpi["cash_out"] > kpi["spend"]
        cash += kpi["cash_collected"] - kpi["cash_out"]
        assert abs(cash - kpi["cash_balance"]) < 1e-6


def test_unfilled_demand_is_not_counted_as_orders():
    layout = default_store_layout()
    for p in layout["products"]:
        p["sizes"] = {s: 0 for s in p["sizes"]}
    kpi = run_simulation(_equal_split, seed=5, weeks=1, layout=layout)["weekly_kpis"][0]
    assert kpi["orders"] == 0 and kpi["unfilled_demand"] > 0


def test_control_stays_stable_through_evaluation_horizon():
    result = run_simulation(_equal_split, seed=11, weeks=11, config=SimConfig(active_cause_ids=["none"]))
    for w, kpi in enumerate(result["weekly_kpis"]):
        rows = result["history"][w * 4:(w + 1) * 4]
        assert kpi["unfilled_demand"] == 0
        assert sum(r["revenue"] for r in rows) / kpi["spend"] > 2.0
        assert kpi["refusal_rate"] < 0.35


def test_coverage_cause_only_applies_in_its_window():
    seen = {}

    def policy(state, w):
        seen[w] = state["attribution"]["coverage"]
        return _equal_split(state, w)

    run_simulation(policy, seed=3, weeks=8, config=SimConfig(active_cause_ids=["tracking_break"]))
    assert seen[2] == seen[7] == 0.78
    assert seen[5] < 0.7
