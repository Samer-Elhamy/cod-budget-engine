import pytest
from jsonschema import ValidationError

from contracts import is_valid, validate


def test_state_requires_currency_egp():
    bad = {
        "store_id": "x",
        "week_start": "2025-01-06",
        "budget_weekly": 1000,
        "cash_available": 500,
        "currency": "USD",
        "ad_sets": [],
        "products": [],
        "history": [],
        "attribution": {"matrix": {}, "coverage": 0.5},
    }
    assert not is_valid("state", bad)
    with pytest.raises(ValidationError):
        validate("state", bad)


def test_decision_engine_enum():
    from sim.demo import demo_store

    state = demo_store(seed=1, weeks=2)
    from core.engine import plan_week

    d = plan_week(state, engine="a")
    validate("decision", d)
    assert d["engine"] == "a"