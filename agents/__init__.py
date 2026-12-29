"""Self-organizing LangGraph agent team."""

from __future__ import annotations

import json

from agents import guard, trigger
from agents.team import run_team
from agents.roles.base import run_agent_step
from gateway.client import CompletionRequest, get_gateway, parse_json_content
from agents import number_guard
from agents.prompts import load as load_prompt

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
) -> dict:
    result = run_team(question, state, mode=mode, tenant_id=tenant_id, constraints=constraints)
    if validate_contract and not result.get("blocked"):
        payload = {
            "question": result.get("question", question),
            "causes_ranked": result.get("causes_ranked", []),
            "recommendation_ar": result.get("recommendation_ar", ""),
            "recommendation_en": result.get("recommendation_en", ""),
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


def translate_constraints(
    message: str,
    state: dict,
    tenant_id: str | None = None,
) -> dict:
    g = guard.check(message)
    if not g["safe"]:
        raise ValueError(f"Message blocked by guard: {g['reasons']}")
    tool_results = [{"note": "no numeric budgets from LLM"}]
    gw = get_gateway()
    messages = [
        {"role": "system", "content": load_prompt("constraint_translator.txt")},
        {"role": "user", "content": message},
    ]
    res = gw.complete(
        CompletionRequest(
            messages=messages,
            tenant_id=tenant_id,
            state=state,
            question=message,
            skip_voi=True,
        ),
    )
    parsed = parse_json_content(res.content)
    if not isinstance(parsed, dict):
        allowed = number_guard.collect_allowed_numbers(tool_results + [state.get("summary") or {}])
        cleaned, _flags = number_guard.audit_numbers(res.content, allowed)
        parsed = parse_json_content(cleaned) or {}
    if not isinstance(parsed, dict):
        parsed = {}
    if validate_contract:
        validate_contract("constraints", parsed)
    return parsed


def creative(
    brief: str,
    state: dict,
    tenant_id: str | None = None,
    selected_discounts: list[dict] | None = None,
    customer_constraints: list[dict] | None = None,
) -> dict:
    g = guard.check(brief)
    if not g["safe"]:
        return {"angles": [], "offers": [], "angles_ar": [], "angles_en": [], "offers_ar": [], "offers_en": [], "trace": [], "cost": 0.0, "blocked": True}
    tool_results: list[dict] = [
        {
            "source": "persisted_store_context",
            "selected_discounts": selected_discounts or [],
            "customer_constraints": customer_constraints or [],
            "instruction": (
                "Use only supplied discounts. Treat customer constraints as binding only "
                "when their status is approved; pending or rejected constraints are context, "
                "not active restrictions. Do not invent missing values. Empty arrays mean "
                "there is no confirmed data for that category. Return every angle and offer "
                "in BOTH Arabic and English using angles_ar, angles_en, offers_ar, and offers_en. "
                "Keep the meaning and factual claims identical in both languages."
            ),
        }
    ]
    out, trace = run_agent_step(
        "creative",
        brief,
        state,
        tool_results,
        tenant_id,
        "creative.txt",
    )
    angles_ar = out.get("angles_ar") or out.get("angles") or []
    offers_ar = out.get("offers_ar") or out.get("offers") or []
    return {
        "angles": angles_ar,
        "offers": offers_ar,
        "angles_ar": angles_ar,
        "angles_en": out.get("angles_en") or [],
        "offers_ar": offers_ar,
        "offers_en": out.get("offers_en") or [],
        "trace": [trace],
        "cost": float(trace.get("cost_usd", 0.0)),
        "blocked": False,
    }


__all__ = [
    "ask_team",
    "translate_constraints",
    "creative",
    "guard",
    "trigger",
]
