"""Wrappers around OR engine (lazy import)."""

from __future__ import annotations

from typing import Any


def plan_week(state: dict[str, Any], constraints: dict[str, Any] | None = None, engine: str = "milp") -> dict[str, Any]:
    try:
        from core.engine import plan_week as _plan
    except ImportError as e:
        raise RuntimeError("OR engine (core.engine.plan_week) is not available") from e
    try:
        return _plan(state, constraints=constraints, engine=engine)
    except Exception as e:
        raise RuntimeError(f"OR engine plan_week failed: {e}") from e


def what_if(
    state: dict[str, Any],
    changes: dict[str, Any],
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        from core.engine import what_if as _wi

        return _wi(state, changes, constraints=constraints)
    except ImportError:
        decision = plan_week(state, constraints=constraints)
        return {"baseline": decision, "changes": changes, "note": "what_if stub"}


def metrics_summary(state: dict[str, Any]) -> dict[str, Any]:
    summary = state.get("summary") or {}
    weekly = state.get("weekly_totals") or state.get("weekly_metrics") or []
    last = weekly[-1] if weekly else {}
    return {
        "profit_week": summary.get("profit_week", last.get("profit")),
        "profit_prev": summary.get("profit_prev"),
        "reject_rate": summary.get(
            "reject_rate",
            summary.get("refusal_rate", last.get("reject_rate", last.get("refusal_rate"))),
        ),
        "spend": summary.get("spend", last.get("spend")),
        "roas": summary.get("roas", last.get("roas")),
        "cash_collected": summary.get("cash_collected", last.get("cash")),
    }