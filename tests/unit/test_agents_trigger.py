from agents.trigger import should_run


def test_trigger_profit_drop():
    assert should_run(None, {"summary": {"profit_week": 80, "profit_prev": 100}})


def test_trigger_validator():
    assert should_run({"validator_violations": ["x"]}, {})