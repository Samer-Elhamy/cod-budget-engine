"""Offline/MOCK diagnosis evaluation harness on known development causes only.

Rules enforced by design:
- Loads ONLY ``sim/causes_known.json`` (never opens sealed or independent sets).
- Snapshot weeks are pre-committed in ``LOCKED_SNAPSHOT_WEEKS`` before running.
- Evaluates D0, S, and S+ on identical CRN snapshots and seeds.
- Reports D0 diagnostic accuracy separately (both strict exact-ID and documented
  symptom-proxy mapping); keeps ``agents/d0.py`` rules unmodified.
- Marks S and S+ accuracy as ``NOT_EVALUABLE_IN_MOCK`` (operational metrics only).
- Labels every output explicitly as MOCK with ``real_tokens=None`` and ``real_cost_usd=None``.
- Saves output outside the repository (default under ``/tmp``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

KNOWN_CAUSES_PATH = ROOT / "sim" / "causes_known.json"
CONTROL_CASE_ID = "__no_cause_control__"
CONTROL_SENTINEL_CAUSE_ID = "__no_cause_control__"
DEFAULT_OUT_PATH = Path("/tmp/cod_eval_known_mock.json")
DEFAULT_QUESTION_AR = "لماذا انخفض الربح هذا الأسبوع؟ تشخيص cause"
DEFAULT_SEEDS = (42, 43, 44)
DEFAULT_MODES = ("d0", "s", "s_plus")

# Pre-committed snapshot weeks locked BEFORE running evaluation.
# Each known cause uses the midpoint of [start_week, min(end_week, 11)].
# Snapshot is captured at policy week_idx = snapshot_week + 1 so snapshot_week
# is the latest completed week inside state["history"].
LOCKED_SNAPSHOT_WEEKS: dict[str, int] = {
    "creative_fatigue": 8,       # active weeks 6..10
    "courier_delay_refusal": 6,  # active weeks 4..8
    "competitor_discount": 7,    # active weeks 5..9
    "size_stockout_pressure": 9, # active weeks 7..11
    "tracking_break": 4,         # active weeks 3..5
    "price_change": 10,          # active weeks 8..12
    CONTROL_CASE_ID: 6,          # neutral mid-horizon control week
}

D0_DIAGNOSIS_LABELS: tuple[str, ...] = (
    "reject_rate_up",
    "profit_drop",
    "low_roas",
    "cash_pressure",
    "unknown",
)

TAXONOMY_WARNING: dict[str, str] = {
    "strict_status": "not_comparable_without_validated_mapping",
    "reason": (
        "Simulator root-cause IDs and D0 metric-symptom IDs use different "
        "taxonomies. A validated cause-to-symptom mapping and scenario "
        "fixtures are required before treating strict exact-ID scores as "
        "root-cause accuracy; proxy mappings are kept separate."
    ),
}

# Documented read-only symptom-level proxy map (does NOT alter d0.py).
# Coarse/ambiguous symptoms (profit_drop, low_roas, cash_pressure, unknown)
# are intentionally left unmapped (None) so accuracy is never inflated.
D0_PROXY_CAUSE_MAP: dict[str, str | None] = {
    "reject_rate_up": "courier_delay_refusal",
    "profit_drop": None,
    "low_roas": None,
    "cash_pressure": None,
    "unknown": None,
}

MOCK_LIMITATIONS: list[str] = [
    "Executed strictly in offline MOCK mode using fake/text-gen.",
    "Fake provider returns fixed/generic responses unrelated to store KPIs or root causes.",
    "S and S+ diagnostic accuracy is NOT_EVALUABLE_IN_MOCK and reported as null.",
    "Token estimates in mock_diagnostics use len//4 approximations, not real provider tokenization.",
    "real_tokens and real_cost_usd are null because no real LLM provider was called.",
    "Known development causes only (sim/causes_known.json); sealed/independent evaluation not run.",
    "profit_week, profit_prev, and cash_collected are None in history-derived metrics_summary.",
]


def load_known_causes(path: Path = KNOWN_CAUSES_PATH) -> list[dict[str, Any]]:
    """Load non-sealed known development causes from ``sim/causes_known.json``."""
    resolved = path.resolve()
    if "sealed" in resolved.name.lower():
        raise ValueError(f"Refusing to load sealed cause file: {resolved}")
    if not resolved.is_file():
        raise FileNotFoundError(f"Known causes file not found: {resolved}")
    data = json.loads(resolved.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Expected a JSON list of known causes")
    return [c for c in data if isinstance(c, dict) and not c.get("sealed", False) and c.get("id")]


def score_set(pred_ids: list[str], truth_ids: list[str]) -> dict[str, Any]:
    """Backwards-compatible set metrics: precision, recall, hit_top1."""
    if not truth_ids:
        return {"precision": 0.0, "recall": 0.0, "hit_top1": False}
    pred_set = set(pred_ids)
    truth_set = set(truth_ids)
    tp = len(pred_set & truth_set)
    prec = tp / len(pred_set) if pred_set else 0.0
    rec = tp / len(truth_set) if truth_set else 0.0
    hit = bool(pred_ids and pred_ids[0] in truth_set)
    return {"precision": round(prec, 3), "recall": round(rec, 3), "hit_top1": hit}


def map_d0_proxy_ids(raw_pred_ids: list[str]) -> list[str]:
    """Map D0 symptom labels via ``D0_PROXY_CAUSE_MAP`` (dropping unmapped labels)."""
    mapped: list[str] = []
    for cid in raw_pred_ids:
        target = D0_PROXY_CAUSE_MAP.get(cid)
        if target and target not in mapped:
            mapped.append(target)
    return mapped


def _ranking_metrics(pred_ids: list[str], truth_ids: list[str]) -> dict[str, Any]:
    truth_set = set(truth_ids)
    if not truth_set:
        return {"hit_at_1": None, "hit_at_3": None, "precision": None, "recall": None, "f1": None, "mrr": None}
    pred_set = set(pred_ids)
    tp = len(pred_set & truth_set)
    prec = tp / len(pred_set) if pred_set else 0.0
    rec = tp / len(truth_set)
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    hit1 = 1.0 if (pred_ids and pred_ids[0] in truth_set) else 0.0
    hit3 = 1.0 if any(pid in truth_set for pid in pred_ids[:3]) else 0.0
    rr = 0.0
    for idx, pid in enumerate(pred_ids, start=1):
        if pid in truth_set:
            rr = 1.0 / idx
            break
    return {
        "hit_at_1": hit1,
        "hit_at_3": hit3,
        "precision": prec,
        "recall": rec,
        "f1": f1,
        "mrr": rr,
    }


def _avg(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def _snapshot_hash(state: dict[str, Any]) -> str:
    payload = json.dumps(state, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_case_snapshot(case_id: str, seed: int, snapshot_week: int) -> dict[str, Any]:
    """Generate a reproducible CRN snapshot where ``snapshot_week`` is the latest history week."""
    from core.baselines import plan_baseline_a
    from sim.config import SimConfig
    from sim.runner import run_policy

    active_ids = [CONTROL_SENTINEL_CAUSE_ID] if case_id == CONTROL_CASE_ID else [case_id]
    cfg = SimConfig(seed=seed, weeks=snapshot_week + 2, active_cause_ids=active_ids)
    captured: dict[str, Any] = {}

    def _capture_policy(state: dict[str, Any], week_idx: int) -> dict[str, Any]:
        if week_idx == snapshot_week + 1:
            captured["state"] = state
        return plan_baseline_a(state)

    run_policy(_capture_policy, seed=seed, weeks=snapshot_week + 2, config=cfg)
    if "state" not in captured:
        raise RuntimeError(f"Failed to capture snapshot for case={case_id}, seed={seed}, week={snapshot_week}")
    return captured["state"]


def _detect_fallback_reason(result: dict[str, Any], mode: str) -> str | None:
    if mode == "d0" or result.get("blocked"):
        return None
    trace = result.get("agent_trace") or []
    for step in trace:
        if step.get("output_injection_flags"):
            return "output_injection"
        if step.get("critic_invalid_response"):
            return "critic_invalid_response"
        if step.get("critic_rejected"):
            return "critic_rejected"
    if not trace:
        return None
    # Detect silent fallback when LLM steps produced no causes_ranked JSON.
    if all("causes_ranked" not in str(s.get("content_summary", "")) for s in trace if s.get("role") in ("diagnostician", "analyst")):
        return "parse_empty"
    return None


def _run_one(
    mode: str,
    case_id: str,
    truth_ids: list[str],
    seed: int,
    snapshot_week: int,
    state: dict[str, Any],
    question: str,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    from agents import ask_team
    from agents.tools.or_tools import metrics_summary_with_notes
    from gateway.client import reset_gateway

    metrics, unavailable_reasons = metrics_summary_with_notes(state)
    snap_hash = _snapshot_hash(state)
    tenant_id = f"eval_mock_{mode}_{case_id}_{seed}"
    record: dict[str, Any] = {
        "mode": mode,
        "case_id": case_id,
        "is_control": case_id == CONTROL_CASE_ID,
        "truth_ids": truth_ids,
        "seed": seed,
        "snapshot_week": snapshot_week,
        "snapshot_hash": snap_hash,
        "metrics_from_history": metrics,
        "metrics_unavailable_reasons": unavailable_reasons,
        "raw_predicted_ids": [],
        "mapped_proxy_ids": [],
        "blocked": False,
        "fallback_reason": None,
        "critic_executed": False,
        "critic_rejected": False,
        "critic_invalid_response": False,
        "number_flag_count": None,
        "mock_tokens_estimated": None,
        "error": None,
    }
    failure: dict[str, Any] | None = None

    os.environ["GATEWAY_FAKE_ONLY"] = "1"
    reset_gateway()
    try:
        res = ask_team(question, state, mode=mode, tenant_id=tenant_id)
    except Exception as exc:  # noqa: BLE001 — record failures without dropping from denominator
        record["error"] = f"{type(exc).__name__}: {exc}"
        failure = {
            "mode": mode,
            "case_id": case_id,
            "seed": seed,
            "error_type": type(exc).__name__,
            "error_message": str(exc),
        }
        return record, failure

    raw_ids = [str(c["cause_id"]) for c in (res.get("causes_ranked") or []) if isinstance(c, dict) and c.get("cause_id")]
    record["raw_predicted_ids"] = raw_ids
    record["mapped_proxy_ids"] = map_d0_proxy_ids(raw_ids) if mode == "d0" else []
    record["blocked"] = bool(res.get("blocked"))
    record["fallback_reason"] = _detect_fallback_reason(res, mode)

    trace = res.get("agent_trace") or []
    critic_steps = [s for s in trace if s.get("role") == "critic"]
    if critic_steps:
        record["critic_executed"] = True
        record["critic_rejected"] = any(bool(s.get("critic_rejected")) for s in critic_steps)
        record["critic_invalid_response"] = any(bool(s.get("critic_invalid_response")) for s in critic_steps)

    if mode in ("s", "s_plus"):
        record["number_flag_count"] = sum(len(s.get("number_flags") or []) for s in trace)
        record["mock_tokens_estimated"] = res.get("tokens")

    return record, None


def _summarize_accuracy(rows: list[dict[str, Any]], use_proxy: bool) -> dict[str, Any]:
    labeled = [r for r in rows if not r["is_control"] and r["error"] is None and not r["blocked"]]
    if not labeled:
        return {"hit_at_1": None, "hit_at_3": None, "precision": None, "recall": None, "f1": None, "mrr": None}
    per_run = [
        _ranking_metrics(r["mapped_proxy_ids"] if use_proxy else r["raw_predicted_ids"], r["truth_ids"])
        for r in labeled
    ]
    return {
        key: _avg([float(m[key]) for m in per_run if m[key] is not None])
        for key in ("hit_at_1", "hit_at_3", "precision", "recall", "f1", "mrr")
    }


def _summarize_mode(mode: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    errors = [r for r in rows if r["error"] is not None]
    blocked = [r for r in rows if r["blocked"]]
    non_blocked = [r for r in rows if r["error"] is None and not r["blocked"]]
    controls = [r for r in non_blocked if r["is_control"]]

    summary: dict[str, Any] = {
        "runs_total": total,
        "exception_rate": round(len(errors) / total, 4) if total else None,
        "guard_block_rate": round(len(blocked) / total, 4) if total else None,
        "real_tokens": None,
        "real_cost_usd": None,
    }

    if mode == "d0":
        ctrl_fp = [r for r in controls if any(cid != "unknown" for cid in r["raw_predicted_ids"])]
        summary.update(
            {
                "accuracy_status": "EVALUABLE_D0_RULES",
                "strict_exact_id": _summarize_accuracy(rows, use_proxy=False),
                "documented_proxy_map": _summarize_accuracy(rows, use_proxy=True),
                "control_false_positive_rate": round(len(ctrl_fp) / len(controls), 4) if controls else None,
                "d0_fallback_rate": None,
                "critic_reject_rate": None,
                "critic_parse_fail_rate": None,
                "number_flag_rate": None,
            }
        )
        return summary

    fallbacks = [r for r in non_blocked if r["fallback_reason"] is not None]
    fb_breakdown: dict[str, int] = {}
    for r in fallbacks:
        reason = str(r["fallback_reason"])
        fb_breakdown[reason] = fb_breakdown.get(reason, 0) + 1

    critic_runs = [r for r in non_blocked if r["critic_executed"]]
    flagged_runs = [r for r in non_blocked if (r["number_flag_count"] or 0) > 0]
    mock_in = sum((r["mock_tokens_estimated"] or {}).get("in", 0) for r in non_blocked)
    mock_out = sum((r["mock_tokens_estimated"] or {}).get("out", 0) for r in non_blocked)
    mock_cached = sum((r["mock_tokens_estimated"] or {}).get("cached", 0) for r in non_blocked)

    summary.update(
        {
            "accuracy_status": "NOT_EVALUABLE_IN_MOCK",
            "strict_exact_id": None,
            "documented_proxy_map": None,
            "control_false_positive_rate": None,
            "d0_fallback_rate": round(len(fallbacks) / len(non_blocked), 4) if non_blocked else None,
            "d0_fallback_breakdown": fb_breakdown,
            "critic_reject_rate": (
                round(sum(1 for r in critic_runs if r["critic_rejected"]) / len(critic_runs), 4)
                if mode == "s_plus" and critic_runs
                else None
            ),
            "critic_parse_fail_rate": (
                round(sum(1 for r in critic_runs if r["critic_invalid_response"]) / len(critic_runs), 4)
                if mode == "s_plus" and critic_runs
                else None
            ),
            "number_flag_rate": round(len(flagged_runs) / len(non_blocked), 4) if non_blocked else None,
            "mock_diagnostics": {
                "token_source": "MOCK_ESTIMATE",
                "mock_tokens_in_total": mock_in,
                "mock_tokens_out_total": mock_out,
                "mock_tokens_cached_total": mock_cached,
            },
        }
    )
    return summary


def validate_output_path(out_path: Path, *, allow_repo_output: bool = False) -> Path:
    resolved = out_path.resolve()
    if not allow_repo_output:
        try:
            resolved.relative_to(ROOT)
        except ValueError:
            return resolved
        raise ValueError(f"Refusing to write evaluation output inside repository: {resolved}")
    return resolved


def run_mock_evaluation(
    *,
    seeds: list[int] | tuple[int, ...] = DEFAULT_SEEDS,
    modes: list[str] | tuple[str, ...] = DEFAULT_MODES,
    question: str = DEFAULT_QUESTION_AR,
    known_causes_path: Path = KNOWN_CAUSES_PATH,
) -> dict[str, Any]:
    """Run reproducible MOCK evaluation across known development causes + no-cause control."""
    known = load_known_causes(known_causes_path)
    cases: list[tuple[str, list[str]]] = [(str(c["id"]), [str(c["id"])]) for c in known]
    cases.append((CONTROL_CASE_ID, []))

    all_rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []

    for case_id, truth_ids in cases:
        if case_id not in LOCKED_SNAPSHOT_WEEKS:
            raise ValueError(f"Missing pre-committed snapshot week for case_id={case_id}")
        snap_week = LOCKED_SNAPSHOT_WEEKS[case_id]
        for seed in seeds:
            state = build_case_snapshot(case_id, seed, snap_week)
            for mode in modes:
                row, err = _run_one(mode, case_id, truth_ids, seed, snap_week, state, question)
                all_rows.append(row)
                if err is not None:
                    failures.append(err)

    metrics_by_mode = {
        mode: _summarize_mode(mode, [r for r in all_rows if r["mode"] == mode]) for mode in modes
    }

    return {
        "execution_mode": "MOCK",
        "is_mock": True,
        "provider": "fake/text-gen",
        "dataset": "known_dev",
        "known_causes_count": len(known),
        "includes_no_cause_control": True,
        "locked_snapshot_weeks": dict(LOCKED_SNAPSHOT_WEEKS),
        "d0_diagnosis_labels": list(D0_DIAGNOSIS_LABELS),
        "taxonomy_warning": dict(TAXONOMY_WARNING),
        "d0_proxy_cause_map": dict(D0_PROXY_CAUSE_MAP),
        "seeds": list(seeds),
        "modes": list(modes),
        "question": question,
        "real_tokens": None,
        "real_cost_usd": None,
        "mock_limitations": list(MOCK_LIMITATIONS),
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "metrics_by_mode": metrics_by_mode,
        "failures_and_exceptions": failures,
        "per_case_runs": all_rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline MOCK diagnosis evaluation on known dev causes.")
    parser.add_argument("--seeds", default="42,43,44", help="Comma-separated CRN seeds.")
    parser.add_argument("--modes", default="d0,s,s_plus", help="Comma-separated modes.")
    parser.add_argument("--out", default=str(DEFAULT_OUT_PATH), help="Output JSON path (must be outside repo).")
    parser.add_argument("--question", default=DEFAULT_QUESTION_AR, help="Diagnosis prompt used across all modes.")
    args = parser.parse_args(argv)

    os.environ["GATEWAY_FAKE_ONLY"] = "1"
    os.environ.setdefault("GATEWAY_LEDGER_DIR", "/tmp/cod_eval_ledger")
    os.environ.setdefault("GATEWAY_REPLAY_DIR", "/tmp/cod_eval_vcr")

    out_path = validate_output_path(Path(args.out))
    seeds = [int(s.strip()) for s in args.seeds.split(",") if s.strip()]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]

    report = run_mock_evaluation(seeds=seeds, modes=modes, question=args.question)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(out_path), "execution_mode": "MOCK", "metrics_by_mode": report["metrics_by_mode"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
