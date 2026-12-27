from agents.eval_diagnosis import main
from sim.causes import load_known_causes


def test_diagnosis_evaluator_loads_known_causes_and_withholds_invalid_scores(capsys):
    assert load_known_causes()
    assert main() == 0
    report = capsys.readouterr().out
    assert "creative_fatigue" in report
    assert '"status": "not_scored"' in report
    assert "different" in report
