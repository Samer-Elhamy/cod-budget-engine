"""Deterministic fixtures for the weekly MILP, estimation and validator."""

from __future__ import annotations

import itertools

import highspy
import pytest

from core.engine import plan_week
from core.estimate import estimate_products
from core.milp import _weekly_response, classify_status, plan_milp, sellable_orders
from core.validator import validate_decision


def product(pid, price=300.0, sizes=None, core=None, options=(0, 0.1, 0.2, 0.3)):
    sizes = sizes or {"M": 10_000}
    return {
        "id": pid, "name": pid, "category": "tops", "price": price, "unit_cost": 40.0,
        "ship_cost": 10.0, "refusal_cost": 5.0, "cod_fee_rate": 0.0,
        "discount_options": list(options), "sizes": sizes,
        "core_sizes": core if core is not None else [],
        "size_weights": {s: 1.0 / len(sizes) for s in sizes}, "stale_value": 0.0,
    }


def make_state(products, matrix, prev, budget=None):
    return {
        "store_id": "s", "week_start": "2026-01-05",
        "budget_weekly": float(budget if budget is not None else sum(prev)),
        "cash_available": 1_000_000.0, "currency": "EGP",
        "ad_sets": [
            {"id": g, "name": g, "spend_last_week": float(x), "status": "active", "product_ids": list(row)}
            for (g, row), x in zip(matrix.items(), prev)
        ],
        "products": products, "history": [],
        "attribution": {"matrix": matrix, "coverage": 0.9},
    }


PAR = {"a": 70.0, "b": 8.0, "kappa": 3000.0, "lam": 0.3, "r0": 0.2, "rho": 0.0, "kappa_r": 5000.0, "eps": 1.1}
TWO = {"g1": {"p1": 1.0}, "g2": {"p2": 1.0}}


def estimates(*pids, **override):
    return {pid: {**PAR, **override} for pid in pids}


def budgets(decision):
    return [a["budget"] for a in decision["allocations"]]


def test_margin_matches_hand_calculation():
    meta = product("p", price=100.0)
    # 0.8 * (100 - 40) - 10 - 0.2 * 5 = 37
    assert _weekly_response(PAR, meta, 0.0)[2] == pytest.approx(37.0)
    # 0.8 * 0.9 * 60 - 10 - 1 = 32.2 with a 10% return rate
    assert _weekly_response({**PAR, "q": 0.1}, meta, 0.0)[2] == pytest.approx(32.2)


def test_budget_moves_to_the_more_profitable_product():
    state = make_state([product("p1", 300.0), product("p2", 120.0)], TWO, [1000, 1000])
    decision = plan_milp(state, None, estimates("p1", "p2"))
    assert budgets(decision) == [1250.0, 750.0]
    assert decision["validator"]["passed"]


def test_mixed_ad_set_is_close_to_brute_force_optimum():
    matrix = {"g1": {"p1": 1.0}, "g2": {"p2": 1.0}, "mix": {"p1": 0.5, "p2": 0.5}}
    products = [product("p1", 300.0), product("p2", 260.0)]
    state = make_state(products, matrix, [2000, 2000, 2000])
    decision = plan_milp(state, {"max_discount": 0}, estimates("p1", "p2"))

    def profit(x):
        total = -sum(x)
        for meta, z in zip(products, (x[0] + x[2] / 2, x[1] + x[2] / 2)):
            demand, _, margin = _weekly_response(PAR, meta, z)
            total += sellable_orders(demand, meta) * margin
        return total

    grid = range(1500, 2501, 20)
    best = max(
        profit((a, b, 6000 - a - b))
        for a, b in itertools.product(grid, grid)
        if 1500 <= 6000 - a - b <= 2500
    )
    assert profit(budgets(decision)) >= best - 0.002 * abs(best)
    # Attributed spend is counted exactly once.
    assert decision["expected"]["profit"] == pytest.approx(profit(budgets(decision)))


def test_size_level_stock_and_core_stockout():
    meta = product("p", sizes={"S": 10, "M": 0, "L": 10}, core=["M"])
    meta["size_weights"] = {"S": 0.25, "M": 0.5, "L": 0.25}
    assert sellable_orders(100.0, meta) == pytest.approx(20.0)
    meta["sizes"]["M"] = 100
    assert sellable_orders(100.0, meta) == pytest.approx(70.0)


def test_sold_out_product_gets_the_minimum():
    state = make_state([product("p1", sizes={"M": 0}), product("p2")], TWO, [1000, 1000])
    assert budgets(plan_milp(state, None, estimates("p1", "p2"))) == [750.0, 1250.0]


@pytest.mark.parametrize("stock,discounted", [(10_000, True), (5, False)])
def test_discount_depends_on_demand_and_stock(stock, discounted):
    state = make_state([product("p1", 1000.0, {"M": stock})], {"g1": {"p1": 1.0}}, [1000])
    decision = plan_milp(state, None, estimates("p1", eps=2.5))
    assert (decision["discounts"][0]["discount"] > 0) is discounted


def test_discount_options_and_cap_are_respected():
    state = make_state(
        [product("p1", 1000.0, options=(0, 0.1)), product("p2", 1000.0)], TWO, [1000, 1000]
    )
    decision = plan_milp(state, {"max_discount": 0.2}, estimates("p1", "p2", eps=2.5))
    assert [d["discount"] for d in decision["discounts"]] == [0.1, 0.2]


def test_min_max_budget_and_pins_hold():
    state = make_state([product("p1", 300.0), product("p2", 120.0)], TWO, [1000, 1000])
    capped = plan_week(state, {"max_budget_per_adset": 1100, "min_budget_per_adset": 800}, use_mpc=False)
    assert capped["validator"]["passed"] and max(budgets(capped)) <= 1100
    pinned = plan_week(state, {"pinned": {"g1": 900.0}}, use_mpc=False)
    assert pinned["validator"]["passed"] and budgets(pinned) == [900.0, 1100.0]


def test_rounding_never_breaks_limits():
    matrix = {f"g{i}": {"p1": 1.0} for i in range(5)}
    state = make_state([product("p1")], matrix, [1000.37, 2000.11, 3000.13, 5999.69, 5999.70])
    decision = plan_week(state, use_mpc=False)
    assert decision["validator"]["passed"], decision["validator"]
    assert round(sum(budgets(decision)), 2) == state["budget_weekly"]


@pytest.mark.parametrize(
    "constraints,budget",
    [({"max_budget_per_adset": 500}, None), (None, 9000), ({"pinned": {"g1": 5000.0}}, None)],
)
def test_infeasible_inputs_issue_no_allocation(constraints, budget):
    state = make_state([product("p1"), product("p2")], TWO, [1000, 1000], budget)
    decision = plan_week(state, constraints, use_mpc=False)
    assert decision["allocations"] == []
    assert not decision["validator"]["passed"]
    assert "NO_SAFE_PLAN" in [v["code"] for v in decision["validator"]["violations"]]


def test_double_counting_matrix_is_refused():
    state = make_state([product("p1"), product("p2")], {"g1": {"p1": 1.0, "p2": 0.5}}, [1000])
    decision = plan_week(state, use_mpc=False)
    assert decision["allocations"] == [] and not decision["validator"]["passed"]


def test_validator_rejects_unknown_ad_set():
    state = make_state([product("p1"), product("p2")], TWO, [1000, 1000])
    decision = plan_milp(state, None, estimates("p1", "p2"))
    decision["allocations"][0]["ad_set_id"] = "ghost"
    codes = [v["code"] for v in validate_decision(state, decision)["violations"]]
    assert "UNKNOWN_ADSET" in codes


def test_solver_states_are_distinct():
    s = highspy.HighsModelStatus
    ok = int(highspy.kSolutionStatusFeasible)
    assert classify_status(s.kOptimal, ok) == "optimal"
    assert classify_status(s.kTimeLimit, ok) == "feasible"
    assert classify_status(s.kTimeLimit, 0) == "failed"
    assert classify_status(s.kInfeasible, 0) == "infeasible"
    assert classify_status(s.kSolveError, ok) == "failed"


def row(week, delivered, refused):
    return {
        "week_start": week, "product_id": "p1", "ad_set_id": "g1", "spend": 1000.0,
        "impressions": 0, "clicks": 0, "orders": 50, "delivered": delivered,
        "refused": refused, "returned": 0, "revenue": 0.0, "size_sales": {},
    }


def test_unresolved_weeks_are_not_zero_refusal(monkeypatch):
    monkeypatch.setenv("COD_ENGINE_ESTIMATE_FAST", "1")
    state = make_state([product("p1")], {"g1": {"p1": 1.0}}, [1000])
    resolved = [row(f"2026-01-{d:02d}", 35, 15) for d in (5, 12, 19)]
    state["history"] = resolved + [row("2026-02-02", 35, 15)]
    base = estimate_products(state)["p1"].means
    pending = [row(f"2025-12-{d:02d}", 0, 0) for d in (1, 8, 15)]
    state["history"] = pending + state["history"]
    with_pending = estimate_products(state)["p1"].means
    assert with_pending["r0"] + with_pending["rho"] * 0.18 > 0.22
    assert base["r0"] > 0.14


def test_a_single_week_falls_back_to_priors():
    state = make_state([product("p1")], {"g1": {"p1": 1.0}}, [1000])
    state["history"] = [row("2026-01-05", 35, 15)]
    assert estimate_products(state)["p1"].method == "prior"


def test_pymc_runs_on_a_one_cpu_machine(monkeypatch):
    pytest.importorskip("pymc")
    monkeypatch.delenv("COD_ENGINE_ESTIMATE_FAST", raising=False)
    monkeypatch.setattr("multiprocessing.cpu_count", lambda: 1)
    state = make_state([product("p1")], {"g1": {"p1": 1.0}}, [1000])
    state["history"] = [row(f"2026-01-{d:02d}", 35, 15) for d in (5, 12, 19, 26)] + [row("2026-02-02", 35, 15)]
    assert estimate_products(state, draws=20, tune=20)["p1"].method == "pymc"

def test_core_stockout_penalty_applies_without_size_weights():
    meta = {
        "sizes": {"S": 100, "M": 0, "L": 100},
        "core_sizes": ["M"],
        "size_weights": {},
    }
    assert sellable_orders(100.0, meta) == pytest.approx(65.0)



def test_return_rate_is_clamped_to_a_valid_probability() -> None:
    meta = product("p", price=100.0)
    margin_at_full_returns = _weekly_response({**PAR, "q": 1.25}, meta, 0.0)[2]
    margin_at_one_hundred_percent = _weekly_response({**PAR, "q": 1.0}, meta, 0.0)[2]
    assert margin_at_full_returns == pytest.approx(margin_at_one_hundred_percent)

def test_invalid_return_rate_cannot_inflate_expected_cash() -> None:
    state = make_state([product("p1", 100.0)], {"g1": {"p1": 1.0}}, [1000])
    invalid = plan_milp(state, None, estimates("p1", q=1.25))
    full_return = plan_milp(state, None, estimates("p1", q=1.0))
    assert invalid["expected"]["cash_collected"] == pytest.approx(0.0)
    assert invalid["expected"]["cash_collected"] == pytest.approx(full_return["expected"]["cash_collected"])



@pytest.mark.parametrize(
    "constraints",
    [
        {"pinned": {"g1": 1300.0}},
        {"pinned": {"g1": 1200.0}, "max_budget_per_adset": 1100.0},
        {"pinned": {"missing-ad-set": 500.0}},
    ],
)
def test_conflicting_or_unknown_pins_refuse_without_allocations(constraints) -> None:
    state = make_state(
        [product("p1", 300.0), product("p2", 120.0)],
        TWO,
        [1000, 1000],
    )
    decision = plan_week(state, constraints, use_mpc=False)
    assert decision["allocations"] == []
    assert not decision["validator"]["passed"]
    assert "NO_SAFE_PLAN" in [v["code"] for v in decision["validator"]["violations"]]
