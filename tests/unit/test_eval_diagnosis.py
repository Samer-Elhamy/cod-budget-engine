from agents.eval_diagnosis import build_report, main


def test_diagnosis_evaluator_loads_known_causes_and_withholds_invalid_scores(capsys):
    report = build_report()
    assert "creative_fatigue" in report["known_root_cause_ids"]
    assert report["d0_diagnosis_level"] == "symptom"
    assert report["evaluation"]["root_cause_accuracy"]["status"] == "NOT_EVALUABLE"
    assert report["evaluation"]["root_cause_accuracy"]["value"] is None
    assert report["evaluation"]["symptom_accuracy"]["value"] is None
    assert report["sealed_data_access"] == "NOT_ACCESSED"

    assert main() == 0
    output = capsys.readouterr().out
    assert '"status": "NOT_EVALUABLE"' in output
    assert '"value": null' in output
