import pytest

from agents import d0, taxonomy
from agents.trigger import evaluate_profit_change, should_run


def test_trigger_profit_drop():
    assert should_run(None, {"summary": {"profit_week": 80, "profit_prev": 100}})


def test_trigger_validator():
    assert should_run({"validator_violations": ["x"]}, {})


@pytest.mark.parametrize(
    ("profit_prev", "profit_week", "expected_status", "expect_drop"),
    [
        # Required examples
        (500, 100, "drop", True),
        (100, -50, "drop", True),
        (-100, -500, "drop", True),
        (-500, -100, "no_drop", False),
        (100, 500, "no_drop", False),
        (100, 100, "no_drop", False),
        (0, -100, "drop", True),
        (100, 0, "drop", True),
        # Additional coverage: small decreases, zero & negative equality, positive-to-negative
        (100, 99.99, "drop", True),
        (-100, -100, "no_drop", False),
        (0, 0, "no_drop", False),
        (0, 50, "no_drop", False),
        (-100, -105, "drop", True),
        (-10, 0, "no_drop", False),
    ],
)
def test_profit_change_rules_consistent_across_d0_and_trigger(
    profit_prev: float,
    profit_week: float,
    expected_status: str,
    expect_drop: bool,
) -> None:
    summary = {"profit_prev": profit_prev, "profit_week": profit_week}
    assert evaluate_profit_change(summary) == expected_status
    assert should_run(None, {"summary": summary}) is expect_drop

    diag = d0.diagnose("كيف حال الربح؟", {"summary": summary})
    signal_ids = [c["cause_id"] for c in diag["causes_ranked"]]
    if expect_drop:
        assert "profit_drop" in signal_ids
        # Symptom label only — never an approved root cause.
        assert "profit_drop" not in taxonomy.ALLOWED_FINAL_CAUSE_IDS
    else:
        assert "profit_drop" not in signal_ids
        assert signal_ids == ["unknown"]


@pytest.mark.parametrize(
    ("profit_prev", "profit_week", "expect_trigger_anomaly"),
    [
        # Missing values (never substitute zero)
        (None, 100, False),
        (100, None, False),
        (None, -100, False),
        (None, None, False),
        # Invalid types
        ("500", 100, False),
        (500, "bad", False),
        (True, 100, False),
        (100, False, False),
        # Non-finite values (insufficient evidence for D0; anomaly trigger fires per Step 3)
        (float("nan"), 100, True),
        (100, float("nan"), True),
        (float("inf"), 100, True),
        (100, float("inf"), True),
        (float("-inf"), 100, True),
        (100, float("-inf"), True),
    ],
)
def test_profit_rule_insufficient_evidence_never_becomes_cause(
    profit_prev,
    profit_week,
    expect_trigger_anomaly: bool,
) -> None:
    summary = {"profit_prev": profit_prev, "profit_week": profit_week}
    assert evaluate_profit_change(summary) == "insufficient_evidence"
    assert d0._rule_profit_drop(summary) is None

    diag = d0.diagnose("ليه الربح متغير؟", {"summary": summary})
    assert [c["cause_id"] for c in diag["causes_ranked"]] == ["unknown"]
    assert "أدلة غير كافية" in diag["causes_ranked"][0]["evidence_ar"]

    # Non-finite KPIs still fire trigger as data anomaly (Step 3 behavior preserved).
    assert should_run(None, {"summary": summary}) is expect_trigger_anomaly


def test_other_d0_rules_still_run_when_profit_evidence_is_insufficient() -> None:
    state = {
        "summary": {
            "profit_prev": None,
            "profit_week": float("nan"),
            "reject_rate": 0.5,
            "roas": 0.8,
            "cash_collected": -200.0,
        }
    }
    diag = d0.diagnose("تشخيص شامل", state)
    ids = {c["cause_id"] for c in diag["causes_ranked"]}
    assert "profit_drop" not in ids
    assert {"reject_rate_up", "low_roas", "cash_pressure"} == ids
