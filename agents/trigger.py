"""When to run the agent team vs D0 only."""

from __future__ import annotations

from typing import Any


def should_run(decision: dict[str, Any] | None, state: dict[str, Any], history: list[Any] | None = None) -> bool:
    summary = (state or {}).get("summary") or {}
    pw = summary.get("profit_week")
    pp = summary.get("profit_prev")
    if pw is not None and pp is not None and float(pp) > 0:
        if (float(pp) - float(pw)) / float(pp) > 0.12:
            return True
    if decision and decision.get("validator_violations"):
        return True
    anomalies = summary.get("anomalies") or []
    if anomalies:
        return True
    if history:
        recent = history[-3:]
        if any(h.get("validator_failed") for h in recent if isinstance(h, dict)):
            return True
    return False