"""When to run the agent team vs D0 only."""

from __future__ import annotations

import math
from typing import Any


MATERIAL_NEGATIVE_PROFIT = -1000.0
KPI_KEYS: tuple[str, ...] = (
    "profit_week",
    "profit_prev",
    "reject_rate",
    "spend",
    "roas",
    "cash_collected",
)


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def non_finite_kpis(summary: dict[str, Any] | None) -> list[str]:
    """Return KPI field names whose numeric value is NaN or +/-Infinity."""
    if not isinstance(summary, dict):
        return []
    bad: list[str] = []
    for key in KPI_KEYS:
        val = summary.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and not math.isfinite(float(val)):
            bad.append(key)
    return bad


def invalid_kpis(summary: dict[str, Any] | None) -> list[str]:
    """Return KPI field names holding impossible finite values.

    - ``roas < 0``
    - ``spend < 0``
    - ``reject_rate < 0`` or ``reject_rate > 1``

    Legitimate losses (negative ``profit_week``, ``profit_prev``, or
    ``cash_collected``) are NOT flagged here.
    """
    if not isinstance(summary, dict):
        return []
    bad: list[str] = []
    roas = summary.get("roas")
    if _is_finite_num(roas) and float(roas) < 0.0:
        bad.append("roas")
    spend = summary.get("spend")
    if _is_finite_num(spend) and float(spend) < 0.0:
        bad.append("spend")
    rr = summary.get("reject_rate")
    if _is_finite_num(rr) and (float(rr) < 0.0 or float(rr) > 1.0):
        bad.append("reject_rate")
    return bad


def has_validator_failure(decision: dict[str, Any] | None) -> bool:
    """Detect validator failures in either engine or legacy flat decision shapes."""
    if not isinstance(decision, dict):
        return False
    if decision.get("validator_violations"):
        return True
    validator = decision.get("validator")
    if isinstance(validator, dict):
        if validator.get("passed") is False:
            return True
        if validator.get("violations"):
            return True
    return False


def evaluate_profit_change(summary: dict[str, Any] | None) -> str:
    """Compare ``profit_week`` against ``profit_prev`` with no minimum threshold.

    Returns one of:
    - ``"drop"``: both values are finite numbers and ``profit_week < profit_prev``
      (including profit-to-loss, zero transitions, and deeper losses).
    - ``"no_drop"``: both values are finite numbers and ``profit_week >= profit_prev``
      (including unchanged or narrowing losses).
    - ``"insufficient_evidence"``: either value is missing, invalid, boolean, or non-finite.
      Zero is never substituted.
    """
    if not isinstance(summary, dict):
        return "insufficient_evidence"
    pw = summary.get("profit_week")
    pp = summary.get("profit_prev")
    if not (_is_finite_num(pw) and _is_finite_num(pp)):
        return "insufficient_evidence"
    return "drop" if float(pw) < float(pp) else "no_drop"


def should_run(decision: dict[str, Any] | None, state: dict[str, Any], history: list[Any] | None = None) -> bool:
    summary = (state or {}).get("summary") or {}
    if non_finite_kpis(summary) or invalid_kpis(summary):
        return True
    profit_status = evaluate_profit_change(summary)
    if profit_status == "drop":
        return True
    if profit_status == "insufficient_evidence":
        pw = summary.get("profit_week")
        pp = summary.get("profit_prev")
        if pp is None and _is_finite_num(pw) and float(pw) <= MATERIAL_NEGATIVE_PROFIT:
            return True
    if has_validator_failure(decision):
        return True
    anomalies = summary.get("anomalies") or []
    if anomalies:
        return True
    if history:
        recent = history[-3:]
        if any(h.get("validator_failed") for h in recent if isinstance(h, dict)):
            return True
    return False