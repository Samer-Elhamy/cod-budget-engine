"""Self-organizing LangGraph agent team."""

from __future__ import annotations

from typing import Any

from agents import guard, trigger
from agents.team import run_team
from agents.roles.base import run_agent_step
from gateway.client import CompletionRequest, get_gateway, parse_json_content
from agents import number_guard
from agents.prompts import load as load_prompt
import json

try:
    from contracts import validate as validate_contract
except ImportError:
    validate_contract = None  # type: ignore[assignment]


def ask_team(
    question: str,
    state: dict,
    mode: str = "d0",
    tenant_id: str | None = None,
    constraints: dict | None = None,
    *,
    auto_escalate: bool = False,
    decision: dict | None = None,
) -> dict:
    result = run_team(
        question,
        state,
        mode=mode,
        tenant_id=tenant_id,
        constraints=constraints,
        auto_escalate=auto_escalate,
        decision=decision,
    )
    if validate_contract and not result.get("blocked"):
        payload = {
            "question": result.get("question", question),
            "causes_ranked": result.get("causes_ranked", []),
            "recommendation_ar": result.get("recommendation_ar", ""),
            "numbers_from_code": result.get("numbers_from_code") or {},
            "agent_trace": result.get("agent_trace", []),
            "tokens": result.get("tokens", {"in": 0, "out": 0, "cached": 0}),
            "cost_usd": float(result.get("cost_usd", 0.0)),
            "mode": result.get("mode", mode),
        }
        if result.get("replay_id"):
            payload["replay_id"] = result["replay_id"]
        validate_contract("diagnosis", payload)
    return result


def translate_constraints(message: str, state: dict) -> dict:
    g = guard.check(message)
    if not g["safe"]:
        raise ValueError(f"Message blocked by guard: {g['reasons']}")
    tool_results = [{"note": "no numeric budgets from LLM"}]
    gw = get_gateway()
    messages = [
        {"role": "system", "content": load_prompt("constraint_translator.txt")},
        {"role": "user", "content": guard.wrap_untrusted("user_message", message)},
    ]
    res = gw.complete(
        CompletionRequest(messages=messages, state=state, skip_voi=True),
    )
    evidence = number_guard.build_evidence_index(
        tool_results=tool_results,
        state_summary=state.get("summary") if isinstance(state, dict) else None,
        user_message=message,
    )
    raw_parsed = parse_json_content(res.content)
    if isinstance(raw_parsed, dict):
        parsed, _report = number_guard.audit_structured(
            raw_parsed,
            evidence,
            role="constraint_translator",
        )
    else:
        parsed = {}
    if not isinstance(parsed, dict):
        parsed = {}
    if validate_contract:
        validate_contract("constraints", parsed)
    return parsed


def creative(brief: str, state: dict) -> dict:
    g = guard.check(brief)
    if not g["safe"]:
        return {"angles": [], "offers": [], "trace": [], "cost": 0.0, "blocked": True}
    tool_results: list[dict] = []
    out, trace = run_agent_step(
        "creative",
        brief,
        state,
        tool_results,
        None,
        "creative.txt",
    )
    return {
        "angles": out.get("angles", []),
        "offers": out.get("offers", []),
        "trace": [trace],
        "cost": trace.get("cost_usd", 0.0),
    }


__all__ = [
    "ask_team",
    "translate_constraints",
    "creative",
    "guard",
    "trigger",
]