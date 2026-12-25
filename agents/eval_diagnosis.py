"""Evaluate diagnosis against known vs sealed causes."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("GATEWAY_FAKE_ONLY", "1")

# States exercise D0 rules; related_known_cause_id links to sim/causes_known.json semantics.
KNOWN_FIXTURES: list[dict] = [
    {
        "name": "courier_delay_refusal",
        "related_known_cause_id": "courier_delay_refusal",
        "state": {
            "summary": {
                "profit_week": 800,
                "profit_prev": 1500,
                "reject_rate": 0.42,
                "roas": 1.8,
            }
        },
        "expected_top1_d0": "reject_rate_up",
    },
    {
        "name": "creative_fatigue_roas",
        "related_known_cause_id": "creative_fatigue",
        "state": {
            "summary": {
                "profit_week": 600,
                "profit_prev": 2000,
                "reject_rate": 0.22,
                "roas": 1.05,
            }
        },
        "expected_top1_d0": "profit_drop",
    },
    {
        "name": "size_stockout_pressure",
        "related_known_cause_id": "size_stockout_pressure",
        "state": {
            "summary": {
                "profit_week": 1200,
                "profit_prev": 2100,
                "reject_rate": 0.28,
                "roas": 1.15,
            }
        },
        "expected_top1_d0": "profit_drop",
    },
    {
        "name": "competitor_discount",
        "related_known_cause_id": "competitor_discount",
        "state": {
            "summary": {
                "profit_week": 900,
                "profit_prev": 1100,
                "reject_rate": 0.18,
                "roas": 1.1,
            }
        },
        "expected_top1_d0": "low_roas",
    },
    {
        "name": "cash_pressure",
        "related_known_cause_id": "price_change",
        "state": {
            "summary": {
                "profit_week": 1500,
                "profit_prev": 1600,
                "reject_rate": 0.2,
                "roas": 2.0,
                "cash_collected": -500,
            }
        },
        "expected_top1_d0": "cash_pressure",
    },
]

# Fake team maps D0-style ids; used for loose S-mode recall on logistics/inventory signals.
_D0_TO_KNOWN: dict[str, set[str]] = {
    "reject_rate_up": {"courier_delay_refusal", "tracking_break"},
    "stock_out": {"size_stockout_pressure", "creative_fatigue"},
    "profit_drop": {
        "creative_fatigue",
        "size_stockout_pressure",
        "competitor_discount",
        "price_change",
    },
    "low_roas": {"competitor_discount", "creative_fatigue"},
    "cash_pressure": {"price_change"},
}

_S_TO_KNOWN: dict[str, set[str]] = {
    **_D0_TO_KNOWN,
    "reject_rate_up": _D0_TO_KNOWN["reject_rate_up"],
}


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


def _aggregate_hits(rows: list[dict], key: str) -> dict:
    if not rows:
        return {"n": 0, "top1_accuracy": 0.0}
    hits = sum(1 for r in rows if r.get(key))
    return {"n": len(rows), "top1_accuracy": round(hits / len(rows), 3)}


def main() -> int:
    from agents import ask_team
    from agents.prompts import verify_frozen
    from sim.causes import load_known_causes, load_sealed_causes

    known_catalog = load_known_causes()
    known_ids = [c["id"] for c in known_catalog]
    sealed_path = ROOT / "sim" / "causes_sealed.json"
    sealed = _load_json(sealed_path)

    d0_rows: list[dict] = []
    s_rows: list[dict] = []

    for fx in KNOWN_FIXTURES:
        q = "لماذا انخفض الربح هذا الأسبوع؟"
        d0 = ask_team(q, fx["state"], mode="d0")
        pred_d0 = [c["cause_id"] for c in d0.get("causes_ranked", [])]
        hit_d0 = bool(pred_d0 and pred_d0[0] == fx["expected_top1_d0"])
        top1 = pred_d0[0] if pred_d0 else None
        known_id = fx["related_known_cause_id"]
        hit_known = bool(top1 and known_id in _D0_TO_KNOWN.get(top1, {top1}))
        d0_rows.append(
            {
                "fixture": fx["name"],
                "related_known_cause_id": known_id,
                "pred_top1": top1,
                "expected_top1_d0": fx["expected_top1_d0"],
                "hit_top1_d0": hit_d0,
                "hit_known_cause": hit_known,
            }
        )

        s_diag = ask_team(f"{q} تشخيص cause", fx["state"], mode="s", tenant_id="eval")
        pred_s = [c["cause_id"] for c in s_diag.get("causes_ranked", [])]
        related = fx["related_known_cause_id"]
        hit_s = related in pred_s or any(
            related in _S_TO_KNOWN.get(pid, set()) for pid in pred_s
        )
        s_rows.append(
            {
                "fixture": fx["name"],
                "related_known_cause_id": related,
                "pred_ids": pred_s,
                "hit_known_recall": hit_s,
                "cost_usd": s_diag.get("cost_usd", 0.0),
            }
        )

    prompt_drift = verify_frozen()
    known_acc = _aggregate_hits(d0_rows, "hit_known_cause")
    report: dict = {
        "provider": "fake/replay (GATEWAY_FAKE_ONLY)",
        "known_catalog_ids": known_ids,
        "known_cause_diagnosis_accuracy": {
            "layer": "d0_rules_mapped_to_sim_known_ids",
            "n_fixtures": known_acc["n"],
            "accuracy": known_acc["top1_accuracy"],
            "note": "Maps D0 cause_id to sim known ids via _D0_TO_KNOWN; not LLM sim-id literal match.",
        },
        "d0_rule_eval": {
            "aggregate": _aggregate_hits(d0_rows, "hit_top1_d0"),
            "known_cause_aggregate": known_acc,
            "per_fixture": d0_rows,
        },
        "s_team_eval": {
            "aggregate": _aggregate_hits(s_rows, "hit_known_recall"),
            "per_fixture": s_rows,
            "note": "Fake provider emits rule-style cause_ids; recall uses S_TO_KNOWN map - not full sim-id alignment.",
        },
        "known_causes_literal_id_score": {
            "note": "Direct sim-id match; D0 emits rule ids so expect low unless team mode.",
            "score": score_set(
                [r["pred_top1"] for r in d0_rows if r.get("pred_top1")],
                known_ids,
            ),
        },
        "prompts_frozen": not prompt_drift,
        "prompt_drift_errors": prompt_drift,
    }

    if sealed is not None:
        sealed_ids = [
            str(c.get("id") or c.get("cause_id"))
            for c in sealed
            if isinstance(c, dict)
        ]
        report["sealed_causes"] = {
            "status": "evaluated",
            "n_sealed": len(sealed_ids),
            "score": score_set(
                [c for row in s_rows for c in row.get("pred_ids", [])],
                sealed_ids,
            ),
        }
    else:
        report["sealed_causes"] = {
            "status": "pending_supervisor_input",
            "reason": f"{sealed_path.name} absent (gitignored); sealed set not opened.",
            "score": None,
        }

    out = Path(__file__).resolve().parent / "eval_results.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())