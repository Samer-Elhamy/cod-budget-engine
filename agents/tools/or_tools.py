"""Wrappers around OR engine (lazy import)."""

from __future__ import annotations

import math
from typing import Any


_AGENT_ONLY_KEYS = ("summary", "weekly_totals", "weekly_metrics")


def _core_state(state: dict[str, Any]) -> dict[str, Any]:
    """Drop agent-only KPI fields that the core state contract does not accept."""
    if isinstance(state, dict) and any(k in state for k in _AGENT_ONLY_KEYS):
        return {k: v for k, v in state.items() if k not in _AGENT_ONLY_KEYS}
    return state


def plan_week(state: dict[str, Any], constraints: dict[str, Any] | None = None, engine: str = "milp") -> dict[str, Any]:
    try:
        from core.engine import plan_week as _plan
    except ImportError as e:
        raise RuntimeError("OR engine (core.engine.plan_week) is not available") from e
    try:
        return _plan(_core_state(state), constraints=constraints, engine=engine)
    except Exception as e:
        raise RuntimeError(f"OR engine plan_week failed: {e}") from e


def what_if(
    state: dict[str, Any],
    changes: dict[str, Any],
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        from core.engine import what_if as _wi

        return _wi(_core_state(state), changes, constraints=constraints)
    except ImportError:
        decision = plan_week(state, constraints=constraints)
        return {"baseline": decision, "changes": changes, "note": "what_if stub"}


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _first_finite(*values: Any) -> Any:
    for val in values:
        if _is_finite_num(val):
            return val
    return None


def _derive_from_history(state: dict[str, Any]) -> tuple[dict[str, float | None], dict[str, str]]:
    """Derive KPIs strictly from ``state['history']`` (never cause IDs or sim config).

    Formulas on rows sharing the latest ``week_start``:
    - ``spend``: sum of numeric ``spend`` values.
    - ``roas``: ``sum(revenue) / sum(spend)`` when both exist and ``spend > 0``.
    - ``reject_rate``: ``sum(refused) / (sum(delivered) + sum(refused))`` when denominator > 0.
    - ``profit_week``, ``profit_prev``, ``cash_collected``: kept ``None`` because unit/ship/
      refusal/COD costs and courier settlement cash inflows are absent from history rows.
    """
    derived: dict[str, float | None] = {
        "profit_week": None,
        "profit_prev": None,
        "reject_rate": None,
        "spend": None,
        "roas": None,
        "cash_collected": None,
    }
    reasons: dict[str, str] = {
        "profit_week": "unit, shipping, refusal, and COD fee costs are not present in state['history']",
        "profit_prev": "unit, shipping, refusal, and COD fee costs are not present in state['history']",
        "cash_collected": "courier settlement cash inflows are not present in state['history']",
    }

    history = state.get("history")
    if not isinstance(history, list) or not history:
        missing = "state['history'] is missing or empty"
        reasons["spend"] = missing
        reasons["roas"] = missing
        reasons["reject_rate"] = missing
        return derived, reasons

    weeks = [str(r["week_start"]) for r in history if isinstance(r, dict) and r.get("week_start")]
    if not weeks:
        missing = "no history rows contain week_start"
        reasons["spend"] = missing
        reasons["roas"] = missing
        reasons["reject_rate"] = missing
        return derived, reasons

    latest_week = max(weeks)
    rows = [r for r in history if isinstance(r, dict) and str(r.get("week_start", "")) == latest_week]

    spend_vals = [float(r["spend"]) for r in rows if _is_finite_num(r.get("spend"))]
    rev_vals = [float(r["revenue"]) for r in rows if _is_finite_num(r.get("revenue"))]
    deliv_vals = [float(r["delivered"]) for r in rows if _is_finite_num(r.get("delivered"))]
    ref_vals = [float(r["refused"]) for r in rows if _is_finite_num(r.get("refused"))]

    total_spend = sum(spend_vals) if spend_vals else None
    total_rev = sum(rev_vals) if rev_vals else None

    if total_spend is not None:
        derived["spend"] = round(total_spend, 4)
    else:
        reasons["spend"] = "no numeric spend values in latest history week"

    if total_rev is None:
        reasons["roas"] = "no numeric revenue values in latest history week"
    elif total_spend is None or total_spend == 0.0:
        reasons["roas"] = "spend is missing or zero in latest history week"
    elif total_spend < 0.0:
        reasons["roas"] = "spend is negative in latest history week"
    else:
        derived["roas"] = round(total_rev / total_spend, 6)

    if not deliv_vals and not ref_vals:
        reasons["reject_rate"] = "no numeric delivered/refused counts in latest history week"
    elif not ref_vals or not deliv_vals:
        reasons["reject_rate"] = "incomplete delivered/refused counts in latest history week"
    else:
        denom = sum(deliv_vals) + sum(ref_vals)
        if denom <= 0.0:
            reasons["reject_rate"] = "delivered + refused is zero in latest history week"
        else:
            derived["reject_rate"] = round(sum(ref_vals) / denom, 6)

    return derived, reasons


def metrics_summary_with_notes(state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Return ``(summary_dict, unavailable_reasons)``.

    Preserves valid values already provided in ``summary``, ``weekly_totals``, or
    ``weekly_metrics``, and fills only missing (``None``) KPIs from ``state['history']``.
    """
    safe_state = state if isinstance(state, dict) else {}
    summary = safe_state.get("summary") if isinstance(safe_state.get("summary"), dict) else {}
    weekly = safe_state.get("weekly_totals") or safe_state.get("weekly_metrics") or []
    last = weekly[-1] if isinstance(weekly, list) and weekly and isinstance(weekly[-1], dict) else {}

    out: dict[str, Any] = {
        "profit_week": summary.get("profit_week", last.get("profit")),
        "profit_prev": summary.get("profit_prev"),
        "reject_rate": _first_finite(
            summary.get("reject_rate"),
            summary.get("refusal_rate"),
            last.get("reject_rate"),
            last.get("refusal_rate"),
        ),
        "spend": summary.get("spend", last.get("spend")),
        "roas": summary.get("roas", last.get("roas")),
        "cash_collected": summary.get("cash_collected", last.get("cash")),
    }

    derived, derived_reasons = _derive_from_history(safe_state)
    reasons: dict[str, str] = {}
    for key, val in list(out.items()):
        if not _is_finite_num(val):
            if derived[key] is not None:
                out[key] = derived[key]
            else:
                out[key] = None
                if key in derived_reasons:
                    reasons[key] = derived_reasons[key]

    return out, reasons


def metrics_summary(state: dict[str, Any]) -> dict[str, Any]:
    """Return weekly KPI dict, preserving explicit summaries and deriving missing KPIs from history."""
    out, _reasons = metrics_summary_with_notes(state)
    return out
