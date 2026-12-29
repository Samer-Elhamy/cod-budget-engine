"""Fixed diagnosis root-cause taxonomy, predefined-case matching, and triage.

Design rules:
- Final approved root causes are strictly the non-sealed IDs in
  ``sim/causes_known.json`` plus ``"unknown"`` (never dynamically extended).
- Never imports ``load_sealed_causes`` or touches ``sim/causes_sealed.json``.
- D0 symptom labels (``reject_rate_up``, ``profit_drop``, ``low_roas``,
  ``cash_pressure``) are preserved as diagnostic signals, never final root causes.
- Predefined-case matching uses existing D0 rules and safe KB entries only,
  at zero LLM tokens.
- Escalation depends on case severity and complexity, not unfamiliarity alone.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import kb
from agents import d0, trigger
from agents.orchestrator import EscalationLevel, pipeline_for_level

_ROOT = Path(__file__).resolve().parents[1]
_KNOWN_CAUSES_PATH = _ROOT / "sim" / "causes_known.json"

UNKNOWN_CAUSE_ID = "unknown"
L0_ELIGIBLE_KB_KINDS: frozenset[str] = frozenset({"playbook", "checklist"})
D0_SYMPTOM_SIGNALS: frozenset[str] = frozenset(
    {
        "reject_rate_up",
        "profit_drop",
        "low_roas",
        "cash_pressure",
    }
)


def _load_approved_root_causes() -> frozenset[str]:
    """Load the fixed set of non-sealed approved root-cause IDs (read-only)."""
    if not _KNOWN_CAUSES_PATH.is_file():
        return frozenset()
    data = json.loads(_KNOWN_CAUSES_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return frozenset()
    ids = {
        str(entry["id"]).strip()
        for entry in data
        if isinstance(entry, dict) and not entry.get("sealed", False) and str(entry.get("id") or "").strip()
    }
    return frozenset(ids)


APPROVED_ROOT_CAUSE_IDS: frozenset[str] = _load_approved_root_causes()
ALLOWED_FINAL_CAUSE_IDS: frozenset[str] = APPROVED_ROOT_CAUSE_IDS | {UNKNOWN_CAUSE_ID}


def unknown_diagnosis_entry(
    evidence_ar: str = "لم يطابق أي سبب جذري معتمد في التصنيف الثابت؛ يلزم مراجعة البيانات.",
) -> dict[str, Any]:
    return {
        "cause_id": UNKNOWN_CAUSE_ID,
        "prob": 0.4,
        "evidence_ar": evidence_ar,
    }


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def enforce_fixed_taxonomy(causes_ranked: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Filter ``causes_ranked`` strictly to the fixed approved root-cause taxonomy.

    Returns ``(accepted_causes, rejected_cause_ids)``.
    Unapproved IDs (including invented labels and raw D0 symptom signals) are
    dropped and never added to the taxonomy.
    """
    if not isinstance(causes_ranked, list):
        return [], []
    accepted: list[dict[str, Any]] = []
    rejected: list[str] = []
    for item in causes_ranked:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("cause_id") or "").strip()
        if cid not in ALLOWED_FINAL_CAUSE_IDS:
            if cid:
                rejected.append(cid)
            continue
        prob = item.get("prob")
        if not _is_finite_num(prob) or not (0.0 <= float(prob) <= 1.0):
            rejected.append(cid)
            continue
        accepted.append(
            {
                "cause_id": cid,
                "prob": round(float(prob), 4),
                "evidence_ar": str(item.get("evidence_ar") or ""),
            }
        )
    return accepted[:5], rejected


def match_predefined_case(question: str, state: dict[str, Any]) -> dict[str, Any]:
    """Match incoming case using existing D0 rules and safe KB entries (zero tokens)."""
    d0_out = d0.diagnose(question, state)
    raw_hits = list(d0_out.get("causes_ranked") or [])
    signal_ids = [
        str(item["cause_id"])
        for item in raw_hits
        if isinstance(item, dict) and str(item.get("cause_id") or "") in D0_SYMPTOM_SIGNALS
    ]

    kb_hits = kb.search(question, k=1) if kb.is_kb_enabled() else []
    kb_doc_ids = [h.document.doc_id for h in kb_hits]
    kb_kinds = [h.document.kind for h in kb_hits]
    l0_eligible_kb_doc_ids = [
        h.document.doc_id for h in kb_hits if h.document.kind in L0_ELIGIBLE_KB_KINDS
    ]

    has_rules = bool(signal_ids)
    has_kb = bool(kb_hits)
    if has_rules and has_kb:
        source = "rules+kb"
    elif has_rules:
        source = "rules"
    elif has_kb:
        source = "kb"
    else:
        source = "none"

    return {
        "matched": has_rules or has_kb,
        "source": source,
        "diagnostic_signals": raw_hits,
        "signal_ids": signal_ids,
        "recommendation_ar": str(d0_out.get("recommendation_ar") or ""),
        "numbers_from_code": dict(d0_out.get("numbers_from_code") or {}),
        "kb_hits": len(kb_hits),
        "kb_doc_ids": kb_doc_ids,
        "kb_kinds": kb_kinds,
        "l0_eligible_kb_doc_ids": l0_eligible_kb_doc_ids,
    }


def _is_severe_profit_drop(summary: dict[str, Any]) -> bool:
    pw = summary.get("profit_week")
    pp = summary.get("profit_prev")
    if _is_finite_num(pw) and _is_finite_num(pp):
        pw_f, pp_f = float(pw), float(pp)
        if pp_f > 0:
            return (pp_f - pw_f) / pp_f > 0.25
        if pp_f == 0:
            return pw_f < 0
        return pw_f < pp_f and (pp_f - pw_f) / abs(pp_f) > 0.25
    return False


def _is_material_negative_profit(summary: dict[str, Any]) -> bool:
    pw = summary.get("profit_week")
    pp = summary.get("profit_prev")
    return _is_finite_num(pw) and not _is_finite_num(pp) and float(pw) <= trigger.MATERIAL_NEGATIVE_PROFIT


def _is_catastrophic_roas(summary: dict[str, Any]) -> bool:
    roas = summary.get("roas")
    spend = summary.get("spend")
    if not _is_finite_num(roas):
        return False
    roas_f = float(roas)
    if roas_f < 0.0:
        return True
    return roas_f <= 0.0 and _is_finite_num(spend) and float(spend) >= 1000.0


def classify_escalation(
    question: str,
    state: dict[str, Any],
    match: dict[str, Any],
    decision: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically choose escalation level L0–L3 based on severity & complexity.

    An unfamiliar case with low severity and no diagnostic signals stays at L0
    (explicit ``unknown`` result, zero LLM tokens).
    """
    safe_state = state if isinstance(state, dict) else {}
    raw_summary = safe_state.get("summary") if isinstance(safe_state.get("summary"), dict) else {}
    numbers = match.get("numbers_from_code") if isinstance(match.get("numbers_from_code"), dict) else {}
    summary = {**numbers, **{k: v for k, v in raw_summary.items() if v is not None}}
    history = safe_state.get("history") if isinstance(safe_state.get("history"), list) else None

    signal_ids = list(match.get("signal_ids") or [])
    bad_kpis = list(
        dict.fromkeys(
            trigger.non_finite_kpis(raw_summary) + trigger.non_finite_kpis(numbers)
        )
    )
    impossible_kpis = list(
        dict.fromkeys(
            trigger.invalid_kpis(raw_summary) + trigger.invalid_kpis(numbers)
        )
    )
    trigger_fired = (
        trigger.should_run(decision, {"summary": summary}, history=history)
        or bool(bad_kpis)
        or bool(impossible_kpis)
    )
    validator_violation = trigger.has_validator_failure(decision)
    history_validator_failed = bool(
        history and any(h.get("validator_failed") for h in history[-3:] if isinstance(h, dict))
    )
    anomalies = bool(summary.get("anomalies")) or bool(bad_kpis) or bool(impossible_kpis)
    profit_drop_severe = _is_severe_profit_drop(summary)
    material_neg_profit = _is_material_negative_profit(summary)
    catastrophic_roas = _is_catastrophic_roas(summary)

    rr = summary.get("reject_rate")
    reject_rate_severe = _is_finite_num(rr) and float(rr) > 0.45

    cash = summary.get("cash_collected")
    cash_negative = _is_finite_num(cash) and float(cash) < 0

    has_any_kpi = any(
        _is_finite_num(summary.get(k))
        for k in ("profit_week", "profit_prev", "reject_rate", "spend", "roas", "cash_collected")
    )
    has_kb = int(match.get("kb_hits") or 0) > 0
    kb_kinds = list(match.get("kb_kinds") or [])
    l0_eligible_kb_doc_ids = list(match.get("l0_eligible_kb_doc_ids") or [])
    has_l0_eligible_kb = bool(l0_eligible_kb_doc_ids)
    multi_signal = len(signal_ids) >= 2

    reasons: list[str] = []
    if validator_violation:
        reasons.append("validator_violation")
    if history_validator_failed:
        reasons.append("history_validator_failed")
    if anomalies:
        reasons.append("anomaly")
    if bad_kpis:
        reasons.append("non_finite_kpi")
    if impossible_kpis:
        reasons.append("invalid_kpi")
    if profit_drop_severe:
        reasons.append("severe_profit_drop")
    elif material_neg_profit:
        reasons.append("material_negative_profit")
    elif trigger_fired:
        reasons.append("trigger_fired")
    if catastrophic_roas:
        reasons.append("catastrophic_roas")
    if reject_rate_severe:
        reasons.append("severe_reject_rate")
    if cash_negative:
        reasons.append("negative_cash")
    if multi_signal:
        reasons.append("multi_signal")
    if len(signal_ids) == 1:
        reasons.append("single_signal")
    if has_kb:
        reasons.append("kb_match")
    if has_l0_eligible_kb:
        reasons.append("kb_l0_eligible")

    if (
        validator_violation
        or history_validator_failed
        or anomalies
        or len(signal_ids) >= 3
        or (
            (profit_drop_severe or material_neg_profit or catastrophic_roas)
            and (multi_signal or reject_rate_severe or cash_negative)
        )
    ):
        level: EscalationLevel = "L3"
    elif (
        trigger_fired
        or profit_drop_severe
        or material_neg_profit
        or catastrophic_roas
        or multi_signal
        or reject_rate_severe
        or cash_negative
    ):
        level = "L2"
    elif len(signal_ids) == 1 and has_any_kpi and not has_l0_eligible_kb:
        level = "L1"
    else:
        level = "L0"
        if not reasons:
            reasons.append("low_severity_no_signal")

    return {
        "level": level,
        "agents_planned": list(pipeline_for_level(level)),
        "reasons": reasons,
        "matched_source": match.get("source", "none"),
        "signal_ids": signal_ids,
        "kb_doc_ids": list(match.get("kb_doc_ids") or []),
        "kb_kinds": kb_kinds,
        "l0_eligible_kb_doc_ids": l0_eligible_kb_doc_ids,
        "non_finite_kpis": bad_kpis,
        "invalid_kpis": impossible_kpis,
    }


def mode_for_level(level: EscalationLevel) -> str:
    """Map escalation level to schema-valid DiagnosisResult.mode."""
    if level == "L0":
        return "d0"
    if level == "L3":
        return "s_plus"
    return "s"
