import pytest

from contracts import validate
from sim.demo import demo_store

from core.baselines import plan_baseline_a, plan_baseline_a2
from core.engine import plan_week
from core.estimate import _aggregate_product_weekly, estimate_products
from core.milp import _product_economics, _product_profit_derivative, _product_shares, plan_milp
from core.mpc import plan_mpc
from core.validator import validate_decision


def test_baselines_sum_budget():
    state = demo_store(seed=3, weeks=6)
    d = plan_baseline_a(state)
    total = sum(a["budget"] for a in d["allocations"])
    assert abs(total - state["budget_weekly"]) < 1.0
    assert all(a["reason_ar"] for a in d["allocations"])


def test_milp_and_validator():
    state = demo_store(seed=5, weeks=8)
    d = plan_milp(state)
    v = validate_decision(state, d)
    assert v["passed"], v["violations"]
    validate("decision", {**d, "validator": v})


def test_plan_week_milp():
    state = demo_store(seed=11, weeks=8)
    d = plan_week(state, engine="milp")
    validate("decision", d)
    assert d["engine"] == "milp"


def test_estimate_returns_params():
    state = demo_store(seed=13, weeks=10)
    post = estimate_products(state)
    assert "p1" in post
    assert "a" in post["p1"].means


def test_mpc_first_week():
    state = demo_store(seed=17, weeks=8)
    d = plan_mpc(state, horizon_weeks=3)
    validate("decision", {**d, "validator": validate_decision(state, d)})


def test_a2_differs_from_a():
    state = demo_store(seed=19, weeks=8)
    da = plan_baseline_a(state)
    d2 = plan_baseline_a2(state)
    assert da["engine"] == "a" and d2["engine"] == "a2"

def test_milp_objective_moves_budget_toward_higher_marginal_profit():
    state = demo_store(seed=23, weeks=6)
    # Keep only two comparable single-product ad sets. The model must put the
    # larger share behind p1 because its marginal expected contribution is higher.
    state["ad_sets"] = [
        ad_set for ad_set in state["ad_sets"] if ad_set["id"] in {"g1", "g2"}
    ]
    state["attribution"]["matrix"] = {
        key: state["attribution"]["matrix"][key] for key in ("g1", "g2")
    }
    # Remove inventory as a confounder: this regression isolates objective
    # direction rather than testing stockout handling.
    for product in state["products"]:
        if product["id"] in {"p1", "p2"}:
            product["sizes"] = {size: 1_000 for size in product["sizes"]}
    state["budget_weekly"] = 7_200.0
    for ad_set in state["ad_sets"]:
        ad_set["spend_last_week"] = 3_600.0

    estimates = {
        "p1": {"a": 40.0, "b": 10.0, "kappa": 1_000.0, "r0": 0.05, "rho": 0.05, "kappa_r": 1_000.0, "eps": 1.0},
        "p2": {"a": 0.01, "b": 0.01, "kappa": 1_000.0, "r0": 0.05, "rho": 0.01, "kappa_r": 1_000.0, "eps": 1.0},
        "p3": {"a": 0.01, "b": 0.01, "kappa": 1_000.0, "r0": 0.05, "rho": 0.01, "kappa_r": 1_000.0, "eps": 1.0},
        "p4": {"a": 0.01, "b": 0.01, "kappa": 1_000.0, "r0": 0.05, "rho": 0.01, "kappa_r": 1_000.0, "eps": 1.0},
    }
    decision = plan_milp(state, estimates=estimates)
    budgets = {row["ad_set_id"]: row["budget"] for row in decision["allocations"]}

    assert budgets["g1"] == pytest.approx(4_500.0, abs=0.02)
    assert budgets["g2"] == pytest.approx(2_700.0, abs=0.02)
    assert sum(budgets.values()) == pytest.approx(state["budget_weekly"], abs=0.02)
    assert decision["expected"]["profit"] > -decision["expected"]["spend"]


def test_milp_respects_cash_pins_and_discount_constraints():
    state = demo_store(seed=29, weeks=6)
    state["budget_weekly"] = 18_000.0
    for ad_set in state["ad_sets"]:
        ad_set["spend_last_week"] = 3_600.0
    estimates = {
        product["id"]: {
            "a": 12.0, "b": 3.0, "kappa": 800.0,
            "r0": 0.12, "rho": 0.15, "kappa_r": 1_000.0, "eps": 1.3,
        }
        for product in state["products"]
    }
    decision = plan_milp(
        state,
        constraints={
            "max_change_pct": 0.25,
            "cash_floor": 1_000.0,
            "pinned": {"g1": 3_600.0},
            "max_discount": 0.1,
            "no_discount_products": ["p1"],
        },
        estimates=estimates,
    )
    budgets = {row["ad_set_id"]: row["budget"] for row in decision["allocations"]}
    discounts = {row["product_id"]: row["discount"] for row in decision["discounts"]}
    assert budgets["g1"] == pytest.approx(3_600.0)
    assert discounts["p1"] == 0.0
    assert all(value <= 0.1 for value in discounts.values())


def test_milp_fails_closed_when_cash_floor_makes_budget_infeasible():
    state = demo_store(seed=31, weeks=4)
    state["cash_available"] = 500.0
    with pytest.raises(ValueError, match="الكاش المتاح"):
        plan_milp(state, constraints={"cash_floor": 100.0})


def test_validator_rejects_budget_above_cash_after_reserve():
    state = demo_store(seed=37, weeks=4)
    state["cash_available"] = 5_000.0
    decision = plan_week(state, engine="a2", use_mpc=False)
    result = validate_decision(state, decision, {"cash_floor": 1_000.0})
    assert not result["passed"]
    assert "CASH_SPEND_CAP" in {item["code"] for item in result["violations"]}


def test_validator_rejects_duplicate_and_unknown_allocations():
    state = demo_store(seed=41, weeks=4)
    decision = plan_week(state, engine="a2", use_mpc=False)
    decision["allocations"].append(dict(decision["allocations"][0]))
    decision["allocations"].append({
        "ad_set_id": "unknown-adset", "budget": 0.0, "prev_budget": 0.0,
        "change_pct": 0.0, "reason_ar": "اختبار", "reason_code": "test",
    })
    result = validate_decision(state, decision)
    codes = {item["code"] for item in result["violations"]}
    assert "DUPLICATE_ADSET" in codes
    assert "UNKNOWN_ADSET" in codes


def test_estimator_does_not_apply_attribution_share_twice():
    state = {
        "attribution": {"matrix": {"mixed-adset": {"p1": 0.5, "p2": 0.5}}},
        "history": [{
            "product_id": "p1",
            "ad_set_id": "mixed-adset",
            "spend": 500.0,
            "orders": 12,
            "delivered": 10,
            "refused": 2,
        }],
    }
    weekly = _aggregate_product_weekly(state)
    assert weekly["p1"][0][0] == 500.0


def test_profit_economics_matches_hand_calculation_without_double_refusal_factor():
    product = {
        "price": 100.0,
        "unit_cost": 20.0,
        "ship_cost": 10.0,
        "refusal_cost": 5.0,
        "cod_fee_rate": 0.1,
        "sizes": {"M": 100},
        "return_rate": 0.0,
    }
    parameters = {
        "a": 0.0, "b": 10.0, "kappa": 1_000.0,
        "r0": 0.2, "rho": 0.0, "kappa_r": 1_000.0, "eps": 1.0,
    }
    result = _product_economics(product, parameters, weekly_spend=0.0, discount=0.0)

    # 10 orders × ((80% × (90 - 20)) - 10 shipping - 1 refusal cost)
    assert result["orders"] == 10.0
    assert result["contribution"] == pytest.approx(450.0)
    assert result["cash_collected"] == pytest.approx(10 * 0.8 * 90 * 4 / 7)


def test_milp_profit_derivative_matches_finite_difference():
    product = {
        "price": 500.0, "unit_cost": 120.0, "ship_cost": 35.0,
        "refusal_cost": 25.0, "cod_fee_rate": 0.03,
        "sizes": {"M": 1000, "L": 1000}, "return_rate": 0.04,
    }
    parameters = {
        "a": 18.0, "b": 4.0, "kappa": 1_400.0,
        "r0": 0.08, "rho": 0.16, "kappa_r": 1_200.0, "eps": 1.2,
    }
    spend = 1_250.0
    step = 0.01
    upper = _product_economics(product, parameters, spend + step, 0.1)["contribution"]
    lower = _product_economics(product, parameters, spend - step, 0.1)["contribution"]
    finite_difference = (upper - lower) / (2 * step)
    analytic = _product_profit_derivative(product, parameters, spend, 0.1)
    assert analytic == pytest.approx(finite_difference, rel=1e-5, abs=1e-7)


def test_return_rate_estimate_uses_mature_return_history_and_prior(monkeypatch):
    from core.estimate import estimate_products

    monkeypatch.setenv("COD_ENGINE_ESTIMATE_FAST", "1")
    state = {
        "products": [{"id": "p1", "category": "tops"}],
        "history": [
            {
                "week_start": "2026-12-07",
                "product_id": "p1", "ad_set_id": "g1", "spend": 1000.0,
                "orders": 12, "delivered": 10, "refused": 2, "returned": 2,
            },
            {
                "week_start": "2026-12-14",
                "product_id": "p1", "ad_set_id": "g1", "spend": 1200.0,
                "orders": 10, "delivered": 8, "refused": 2, "returned": 0,
            },
            {
                "week_start": "2026-12-21",
                "product_id": "p1", "ad_set_id": "g1", "spend": 900.0,
                "orders": 10, "delivered": 9, "refused": 1, "returned": 0,
            },
        ],
    }
    posterior = estimate_products(state)["p1"]
    # The most recent two weeks are not mature for a 14-day return window.
    assert posterior.means["return_rate"] == pytest.approx(2.8 / 30.0)


def test_low_coverage_uses_uniform_store_level_product_mix():
    state = demo_store(seed=43, weeks=4)
    state["attribution"]["coverage"] = 0.5
    shares = _product_shares(state, state["ad_sets"], aggregate_mode=True)
    expected_ids = {product["id"] for product in state["products"]}
    expected_share = 1.0 / len(expected_ids)
    assert set(shares) == {ad_set["id"] for ad_set in state["ad_sets"]}
    for row in shares.values():
        assert set(row) == expected_ids
        assert all(value == pytest.approx(expected_share) for value in row.values())


def test_high_coverage_fails_closed_for_unmapped_adset():
    state = demo_store(seed=47, weeks=4)
    ad_set = state["ad_sets"][0]
    ad_set["product_ids"] = []
    state["attribution"]["matrix"].pop(ad_set["id"], None)
    with pytest.raises(ValueError, match="لا توجد نسبة إسناد موثوقة"):
        _product_shares(state, [ad_set], aggregate_mode=False)
