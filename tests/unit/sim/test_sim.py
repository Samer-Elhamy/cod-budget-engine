import pytest

from contracts import validate
from sim import demo_store, run_policy
from sim.config import SimConfig
from sim.engine import ProductRuntime, SimState, expected_daily_orders, simulate_week
from sim.rng import CRN
from collections import deque
from datetime import date


def test_demo_store_validates():
    state = demo_store(seed=99, weeks=4)
    validate("state", state)
    assert state["currency"] == "EGP"
    assert len(state["history"]) > 0


def test_run_policy_crn_deterministic():
    from core.engine import plan_week

    def policy(s, w):
        return plan_week(s, engine="a2")

    r1 = run_policy(policy, seed=7, weeks=3, config=SimConfig(seed=7, weeks=3))
    r2 = run_policy(policy, seed=7, weeks=3, config=SimConfig(seed=7, weeks=3))
    assert r1["total_profit"] == r2["total_profit"]

def test_expected_daily_orders_converts_weekly_demand_once():
    assert expected_daily_orders(10.0, 2.0) == pytest.approx(1.9428571429)
    assert expected_daily_orders(10.0, 2.0, days_per_week=5) == pytest.approx(2.0)


def test_refused_return_restores_inventory_to_the_origin_product(monkeypatch):
    class FixedRng:
        def poisson(self, _mean):
            return 0

        def choice(self, values, p=None):
            return values[0]

        def random(self):
            return 0.5

    monkeypatch.setattr(CRN, "stream", lambda self, *args: FixedRng())
    product = {
        "price": 100.0, "unit_cost": 30.0, "ship_cost": 10.0,
        "refusal_cost": 5.0, "cod_fee_rate": 0.02,
        "sizes": {"M": 2}, "size_weights": {"M": 1.0}, "core_sizes": [],
    }
    layout = {
        "attribution": {"matrix": {"g1": {"p1": 1.0}, "g2": {"p2": 1.0}}},
        "products": [{"id": "p1", **product}, {"id": "p2", **product}],
        "ad_sets": [
            {"id": "g1", "product_ids": ["p1"]},
            {"id": "g2", "product_ids": ["p2"]},
        ],
    }
    params = {
        pid: {
            "a": 0.0, "b": 0.0, "kappa": 800.0, "lam": 0.5,
            "r0": 0.0, "rho": 0.0, "kappa_r": 1_000.0, "eps": 1.0,
        }
        for pid in ("p1", "p2")
    }
    runtime = SimState(
        week_start=date(2025, 1, 6),
        cash=100.0,
        products={"p1": ProductRuntime({"M": 2}), "p2": ProductRuntime({"M": 2})},
        refused_returns=deque([(1, "p1", "M")]),
    )
    simulate_week(
        CRN(1), 0, layout, params, runtime,
        SimConfig(days_per_week=1, weeks=1),
        {"g1": 0.0, "g2": 0.0}, {},
    )

    assert runtime.products["p1"].inventory["M"] == 3
    assert runtime.products["p2"].inventory["M"] == 2


def test_post_delivery_refund_is_recorded_separately_from_gross_revenue(monkeypatch):
    class FixedRng:
        def poisson(self, _mean):
            return 0

        def choice(self, values, p=None):
            return values[0]

        def random(self):
            return 0.5

    monkeypatch.setattr(CRN, "stream", lambda self, *args: FixedRng())
    product = {
        "price": 100.0, "unit_cost": 30.0, "ship_cost": 10.0,
        "refusal_cost": 5.0, "cod_fee_rate": 0.02,
        "sizes": {"M": 2}, "size_weights": {"M": 1.0}, "core_sizes": [],
    }
    layout = {
        "attribution": {"matrix": {"g1": {"p1": 1.0}}},
        "products": [{"id": "p1", **product}],
        "ad_sets": [{"id": "g1", "product_ids": ["p1"]}],
    }
    params = {
        "p1": {
            "a": 0.0, "b": 0.0, "kappa": 800.0, "lam": 0.5,
            "r0": 0.0, "rho": 0.0, "kappa_r": 1_000.0, "eps": 1.0,
        }
    }
    runtime = SimState(
        week_start=date(2025, 1, 6),
        cash=1_000.0,
        products={"p1": ProductRuntime({"M": 2})},
        post_delivery_returns=deque([
            (1, "p1", "g1", "M", 98.0, 68.0, 100.0, "2025-01-06")
        ]),
    )
    rows, kpis, updated = simulate_week(
        CRN(3), 0, layout, params, runtime,
        SimConfig(days_per_week=1, weeks=1),
        {"g1": 0.0}, {},
    )

    return_row = next(row for row in rows if row["returned"] == 1)
    assert return_row["week_start"] == "2025-01-06"
    assert return_row["revenue"] == 0.0
    assert return_row["returned_revenue"] == 100.0
    assert updated.products["p1"].inventory["M"] == 3
    assert updated.cash == 902.0
    assert kpis["cash_collected"] == -98.0
