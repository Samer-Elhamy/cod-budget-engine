"""Self-organizing LangGraph agent team."""

from __future__ import annotations

import json

from agents import constraint_checks, creative_checks, guard, trigger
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


def translate_constraints_with_audit(
    message: str,
    state: dict,
    tenant_id: str | None = None,
) -> tuple[dict, dict]:
    """Translate a client message into validated constraints plus audit metadata.

    Follows the repository ``*_with_audit`` convention so callers that need
    ``number_guard`` drop details, token/cost usage, or ``replay_id`` can read
    them without polluting the ``PlanningConstraints`` contract dict.
    """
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
        CompletionRequest(
            messages=messages,
            tenant_id=tenant_id,
            state=state,
            question=message,
            skip_voi=True,
        ),
    )
    evidence = number_guard.build_evidence_index(
        tool_results=tool_results,
        state_summary=state.get("summary") if isinstance(state, dict) else None,
        user_message=message,
    )
    raw_parsed = parse_json_content(res.content)
    if not isinstance(raw_parsed, dict):
        raise ValueError(
            "Constraints rejected: MALFORMED_JSON: لم يُرجع النموذج كائن JSON صالحًا للقيود."
        )
    pre_validation = constraint_checks.validate_constraints(raw_parsed, state)
    if not pre_validation["passed"]:
        reasons = "; ".join(
            f"{v.get('code', 'INVALID')}: {v.get('message_ar', '')}"
            for v in pre_validation["violations"]
        )
        raise ValueError(f"Constraints rejected: {reasons}")
    parsed, report = number_guard.audit_structured(
        raw_parsed,
        evidence,
        role="constraint_translator",
    )
    if not isinstance(parsed, dict):
        raise ValueError(
            "Constraints rejected: MALFORMED_JSON: تعذر التحقق من بنية القيود المترجمة."
        )
    validation = constraint_checks.validate_constraints(parsed, state)
    if not validation["passed"]:
        reasons = "; ".join(
            f"{v.get('code', 'INVALID')}: {v.get('message_ar', '')}"
            for v in validation["violations"]
        )
        raise ValueError(f"Constraints rejected: {reasons}")
    if validate_contract:
        validate_contract("constraints", parsed)
    raw_tokens = res.tokens or {}
    audit = {
        "number_guard": report.summary(),
        "dropped_constraints": list(report.dropped_constraints),
        "number_flags": list(report.flags),
        "validation": validation,
        "tokens": {
            "in": int(raw_tokens.get("in", 0)),
            "out": int(raw_tokens.get("out", 0)),
            "cached": int(raw_tokens.get("cached", 0)),
        },
        "cost_usd": float(res.cost_usd or 0.0),
        "replay_id": getattr(res, "replay_id", None),
    }
    return parsed, audit


def translate_constraints(
    message: str,
    state: dict,
    tenant_id: str | None = None,
) -> dict:
    parsed, _audit = translate_constraints_with_audit(
        message,
        state,
        tenant_id=tenant_id,
    )
    return parsed


def creative(
    brief: str,
    state: dict,
    tenant_id: str | None = None,
    *,
    approved_discounts: list[dict] | None = None,
    constraints: dict | None = None,
) -> dict:
    g = guard.check(brief)
    if not g["safe"]:
        return {"angles": [], "offers": [], "trace": [], "cost": 0.0, "blocked": True}
    tool_results: list[dict] = []
    if approved_discounts is not None:
        tool_results.append({"approved_discounts": approved_discounts})
    if constraints is not None:
        tool_results.append({"constraints": constraints})
    if isinstance(state, dict) and isinstance(state.get("products"), list):
        tool_results.append(
            {
                "catalog_products": [
                    {
                        "id": p.get("id"),
                        "name": p.get("name"),
                        "discount_options": p.get("discount_options", []),
                    }
                    for p in state["products"]
                    if isinstance(p, dict)
                ]
            }
        )
    out, trace = run_agent_step(
        "creative",
        brief,
        state,
        tool_results,
        tenant_id,
        "creative.txt",
    )
    validation = creative_checks.validate_creative_output(
        out,
        state,
        approved_discounts=approved_discounts,
        constraints=constraints,
    )
    offer_validation = {
        "passed": validation["passed"],
        "violations": list(validation["violations"]),
        "rejected_offers": list(validation["rejected_offers"]),
        "catalog_available": validation["catalog_available"],
        "approved_discounts_available": validation["approved_discounts_available"],
        "discounts_selected": validation["discounts_selected"],
    }
    raw_angles = out.get("angles") if isinstance(out, dict) and isinstance(out.get("angles"), list) else []
    out_check = guard.check_agent_output(out)
    findings = list(out_check["findings"])
    non_str_angles = [a for a in raw_angles if not isinstance(a, str)]
    if non_str_angles:
        nested_check = guard.check_agent_output(
            {"angles": [json.dumps(a, ensure_ascii=False) for a in non_str_angles]}
        )
        findings.extend(nested_check["findings"])
    if findings:
        trace["output_injection_flags"] = findings
        trace["security_rejected"] = True
        offer_validation["passed"] = False
        offer_validation["violations"].append(
            {
                "code": "OUTPUT_SECURITY_REJECTED",
                "message_ar": "تم حجب مخرجات الكريتيف لأسباب أمنية.",
            }
        )
        offer_validation["rejected_offers"] = (
            list(out.get("offers")) if isinstance(out, dict) and isinstance(out.get("offers"), list) else offer_validation["rejected_offers"]
        )
        trace["offer_validation"] = offer_validation
        return {
            "angles": [],
            "offers": [],
            "trace": [trace],
            "cost": float(trace.get("cost_usd", 0.0)),
            "blocked": True,
            "offer_validation": offer_validation,
        }
    trace["offer_validation"] = offer_validation
    return {
        "angles": raw_angles,
        "offers": validation["valid_offers"],
        "trace": [trace],
        "cost": float(trace.get("cost_usd", 0.0)),
        "blocked": False,
        "offer_validation": offer_validation,
    }


__all__ = [
    "ask_team",
    "translate_constraints",
    "translate_constraints_with_audit",
    "creative",
    "guard",
    "trigger",
]
