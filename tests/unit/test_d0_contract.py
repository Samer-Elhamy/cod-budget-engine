from agents.d0 import D0_LABEL_LEVEL, diagnose


def test_d0_explicitly_returns_symptom_level_labels():
    result = diagnose("What changed?", {"summary": {"reject_rate": 0.5}})
    assert result["diagnosis_level"] == "symptom"
    assert result["causes_ranked"]
    assert all(item["label_level"] == "symptom" for item in result["causes_ranked"])
    assert D0_LABEL_LEVEL == "symptom"
