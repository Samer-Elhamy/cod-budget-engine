from contracts import validate
from sim import demo_store, run_policy
from sim.config import SimConfig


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