"""Evaluate diagnosis against known vs sealed causes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_json(path: Path) -> list | dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def score_set(pred_ids: list[str], truth_ids: list[str]) -> dict:
    if not truth_ids:
        return {"precision": 0.0, "recall": 0.0, "hit_top1": False}
    pred_set = set(pred_ids)
    truth_set = set(truth_ids)
    tp = len(pred_set & truth_set)
    prec = tp / len(pred_set) if pred_set else 0.0
    rec = tp / len(truth_set) if truth_set else 0.0
    hit = bool(pred_ids and pred_ids[0] in truth_set)
    return {"precision": round(prec, 3), "recall": round(rec, 3), "hit_top1": hit}


def main() -> int:
    sim_causes = _load_json(ROOT / "sim" / "causes.json")
    sealed = _load_json(ROOT / "sim" / "causes_sealed.json")

    # Demo pred from D0 on minimal fixture
    from agents import ask_team

    state = {
        "summary": {"profit_week": 1000, "profit_prev": 2000, "reject_rate": 0.4, "roas": 1.0},
    }
    diag = ask_team("لماذا انخفض الربح؟", state, mode="d0")
    pred = [c["cause_id"] for c in diag.get("causes_ranked", [])]

    known_truth: list[str] = []
    if isinstance(sim_causes, list):
        known_truth = [c.get("id") or c.get("cause_id") for c in sim_causes if isinstance(c, dict)]
    elif isinstance(sim_causes, dict):
        known_truth = list(sim_causes.get("causes", []))

    report = {
        "known_causes": score_set(pred, [str(x) for x in known_truth if x]),
        "sealed": "sealed set not yet provided",
    }
    if sealed is not None:
        sealed_ids: list[str] = []
        if isinstance(sealed, list):
            sealed_ids = [str(c.get("id") or c.get("cause_id")) for c in sealed if isinstance(c, dict)]
        report["sealed_causes"] = score_set(pred, sealed_ids)
    else:
        report["sealed_causes"] = None

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())