"""Report diagnosis evidence without comparing incompatible ID taxonomies.

The simulator labels root causes (such as courier_delay_refusal), while D0
emits observable metric symptoms (such as reject_rate_up). These identifiers
are not interchangeable. Until a validated mapping exists, this command
reports the inventories and explicitly withholds precision/recall scores.
"""

from __future__ import annotations

import json

from agents.d0 import diagnose
from sim.causes import load_known_causes, load_sealed_causes


def main() -> int:
    known = load_known_causes()
    sealed = load_sealed_causes()
    report = {
        "known_root_cause_ids": [cause["id"] for cause in known],
        "sealed_root_cause_count": len(sealed),
        "d0_diagnosis_labels": [
            "reject_rate_up",
            "profit_drop",
            "low_roas",
            "cash_pressure",
            "unknown",
        ],
        "evaluation": {
            "status": "not_scored",
            "reason": (
                "Simulator root-cause IDs and D0 metric-symptom IDs use different "
                "taxonomies. A validated cause-to-symptom mapping and scenario "
                "fixtures are required before precision/recall can be reported."
            ),
        },
        "empty_state_smoke": diagnose("diagnosis evaluation smoke test", {}),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
