"""Public planning entrypoint."""

from __future__ import annotations

from typing import Any, Literal

from contracts import validate

from core.baselines import plan_baseline_a, plan_baseline_a2
from core.milp import plan_milp
from core.mpc import plan_mpc
from core.validator import validate_decision

EngineName = Literal["a", "a2", "milp"]


def plan_week(
    state: dict[str, Any],
    constraints: dict[str, Any] | None = None,
    engine: EngineName = "milp",
    use_mpc: bool = True,
) -> dict[str, Any]:
    """Plan one week; always runs validator and returns schema-valid decision."""
    validate("state", state)
    if constraints:
        validate("constraints", constraints)

    if engine == "a":
        decision = plan_baseline_a(state, constraints)
    elif engine == "a2":
        decision = plan_baseline_a2(state, constraints)
    elif engine == "milp":
        decision = plan_mpc(state, constraints) if use_mpc else plan_milp(state, constraints)
    else:
        raise ValueError(f"Unknown engine: {engine}")

    v = validate_decision(state, decision, constraints)
    # A planner that refused to issue a plan must never be overridden.
    own = decision.get("validator") or {}
    if own.get("passed") is False:
        seen = {(x["code"], x.get("ad_set_id")) for x in v["violations"]}
        v["violations"] += [x for x in own["violations"] if (x["code"], x.get("ad_set_id")) not in seen]
        v["passed"] = False
    decision["validator"] = v
    validate("decision", decision)
    return decision