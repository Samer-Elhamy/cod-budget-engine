from contracts import validate
from sim.demo import demo_store

from core.baselines import plan_baseline_a, plan_baseline_a2
from core.engine import plan_week
from core.estimate import estimate_products
from core.milp import plan_milp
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
    v = validate_decision(state, d)
    assert v["passed"], v["violations"]
    validate("decision", {**d, "validator": v})


def test_validator_fails_when_budget_exceeds_cap():
    state = demo_store(seed=7, weeks=6)
    d = plan_baseline_a(state)
    d["allocations"][0]["budget"] = state["budget_weekly"] * 0.9
    d["allocations"][1]["budget"] = state["budget_weekly"] * 0.9
    v = validate_decision(state, d)
    assert not v["passed"]
    assert any(x["code"] == "BUDGET_SUM" for x in v["violations"])


def test_a2_differs_from_a():
    state = demo_store(seed=19, weeks=8)
    da = plan_baseline_a(state)
    d2 = plan_baseline_a2(state)
    assert da["engine"] == "a" and d2["engine"] == "a2"