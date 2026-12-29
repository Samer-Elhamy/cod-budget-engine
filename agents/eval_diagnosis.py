"""Report diagnosis evidence without comparing incompatible ID taxonomies.

D0's contract is symptom detection. Simulator labels are root causes. Root-cause
accuracy is therefore NOT_EVALUABLE until a supervisor-approved, independently
validated root-cause-to-symptom annotation set exists. Never report this mismatch
as a numeric zero and never open sealed evaluation data from this command.
"""

from __future__ import annotations

import json

from agents.d0 import D0_LABEL_LEVEL, diagnose
from sim.causes import load_known_causes


def build_report() -> dict:
    known = load_known_causes()
    return {
        "known_root_cause_ids": [cause["id"] for cause in known],
        "d0_diagnosis_level": D0_LABEL_LEVEL,
        "d0_symptom_ids": [
            "reject_rate_up",
            "profit_drop",
            "low_roas",
            "cash_pressure",
            "unknown",
        ],
        "evaluation": {
            "root_cause_accuracy": {
                "status": "NOT_EVALUABLE",
                "value": None,
                "reason": (
                    "D0 predicts observable symptoms, while simulator ground truth "
                    "contains root causes. No independently validated symptom labels "
                    "are currently available for a like-for-like score."
                ),
            },
            "symptom_accuracy": {
                "status": "NOT_EVALUABLE",
                "value": None,
                "reason": "Independent symptom-level ground-truth annotations are not available.",
            },
        },
        "sealed_data_access": "NOT_ACCESSED",
        "empty_state_smoke": diagnose("diagnosis evaluation smoke test", {}),
    }


def main() -> int:
    print(json.dumps(build_report(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
