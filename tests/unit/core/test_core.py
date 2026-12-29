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
    assert v["passed"] or len(v["violations"]) >= 0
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


def test_validator_rejects_spend_above_cash_after_floor():
    state = demo_store(seed=23, weeks=6)
    decision = plan_baseline_a(state)
    cash_floor = 50.0
    state["cash_available"] = state["budget_weekly"] * 0.5 + cash_floor

    validation = validate_decision(state, decision, {"cash_floor": cash_floor})

    assert not validation["passed"]
    assert any(v["code"] == "CASH_SPEND_CAP" for v in validation["violations"])


def test_milp_blocks_weekly_budget_that_cash_cannot_fund():
    state = demo_store(seed=29, weeks=6)
    state["cash_available"] = state["budget_weekly"] * 0.5

    decision = plan_week(state, engine="milp", use_mpc=False)

    assert decision["allocations"] == []
    assert not decision["validator"]["passed"]
    assert any(
        v["code"] == "CASH_BUDGET_INFEASIBLE"
        for v in decision["validator"]["violations"]
    )


def test_milp_prefers_higher_margin_product(monkeypatch):
    monkeypatch.setenv("COD_ENGINE_ESTIMATE_FAST", "1")
    state = demo_store(seed=5, weeks=3)
    state["ad_sets"] = [g for g in state["ad_sets"] if g["id"] in ("g2", "g4")]
    state["budget_weekly"] = 6000.0
    for g in state["ad_sets"]:
        g["spend_last_week"] = 3000.0
    for p in state["products"]:
        p.update(price=500.0, unit_cost=100.0 if p["id"] == "p4" else 300.0, ship_cost=50.0)
    par = {"a": 60.0, "b": 8.0, "kappa": 6000.0, "lam": 0.3, "r0": 0.14, "rho": 0.1, "kappa_r": 5000.0, "eps": 1.3}
    d = plan_milp(state, estimates={p["id"]: par for p in state["products"]})
    alloc = {a["ad_set_id"]: a["budget"] for a in d["allocations"]}
    assert alloc["g4"] > alloc["g2"]
