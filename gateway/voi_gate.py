"""Value-of-information gate: skip LLM when D0 rules suffice."""

from __future__ import annotations

from typing import Any


def should_skip_llm(question: str, state: dict[str, Any] | None, confidence: float) -> bool:
    """Return True when expected value of an LLM call is low."""
    if confidence >= 0.85:
        return True
    q = (question or "").strip().lower()
    if not q:
        return True
    # Obvious metric lookups
    if state and any(k in q for k in ("profit", "ربح", "roas", "spend", "صرف")):
        metrics = state.get("summary") or state.get("weekly_totals") or {}
        if metrics.get("profit_week") is not None and "why" not in q and "ليه" not in q:
            return True
    return False


def estimate_d0_confidence(state: dict[str, Any] | None) -> float:
    if not state:
        return 0.0
    summary = state.get("summary") or {}
    signals = 0
    for key in ("profit_week", "profit_prev", "reject_rate", "cash_collected"):
        if summary.get(key) is not None:
            signals += 1
    return min(1.0, 0.4 + 0.15 * signals)