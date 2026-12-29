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


def _merge_approved_customer_constraints(
    customer_constraints: list[dict] | None,
) -> dict | None:
    """Extract binding constraints strictly from records with status == 'approved'."""
    if not isinstance(customer_constraints, list):
        return None
    max_discount: float | None = None
    no_discount_products: set[str] = set()
    found = False
    for record in customer_constraints:
        if not isinstance(record, dict):
            continue
        if record.get("status") != "approved":
            continue
        payload = record.get("constraints")
        if not isinstance(payload, dict):
            continue
        found = True
        raw_max = payload.get("max_discount")
        if isinstance(raw_max, (int, float)) and not isinstance(raw_max, bool):
            val = float(raw_max)
            max_discount = val if max_discount is None else min(max_discount, val)
        raw_no_disc = payload.get("no_discount_products")
        if isinstance(raw_no_disc, list):
            for pid in raw_no_disc:
                if isinstance(pid, str) and pid.strip():
                    no_discount_products.add(pid.strip())
    if not found:
        return None
    merged: dict = {}
    if max_discount is not None:
        merged["max_discount"] = max_discount
    if no_discount_products:
        merged["no_discount_products"] = sorted(no_discount_products)
    return merged


def creative(
    brief: str,
    state: dict,
    tenant_id: str | None = None,
    selected_discounts: list[dict] | None = None,
    customer_constraints: list[dict] | None = None,
    *,
    approved_discounts: list[dict] | None = None,
    constraints: dict | None = None,
) -> dict:
    g = guard.check(brief)
    if not g["safe"]:
        return {
            "angles": [],
            "offers": [],
            "angles_ar": [],
            "angles_en": [],
            "offers_ar": [],
            "offers_en": [],
            "trace": [],
            "cost": 0.0,
            "blocked": True,
        }

    effective_discounts = (
        approved_discounts if approved_discounts is not None else selected_discounts
    )
    effective_constraints = (
        constraints
        if constraints is not None
        else _merge_approved_customer_constraints(customer_constraints)
    )

    tool_results: list[dict] = [
        {
            "source": "persisted_store_context",
            "selected_discounts": (
                effective_discounts if effective_discounts is not None else []
            ),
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
    if effective_discounts is not None:
        tool_results.append({"approved_discounts": effective_discounts})
    if effective_constraints is not None:
        tool_results.append({"constraints": effective_constraints})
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
    raw_angles_ar = (
        out.get("angles_ar")
        if isinstance(out, dict) and isinstance(out.get("angles_ar"), list)
        else (out.get("angles") if isinstance(out, dict) and isinstance(out.get("angles"), list) else [])
    )
    raw_angles_en = (
        out.get("angles_en")
        if isinstance(out, dict) and isinstance(out.get("angles_en"), list)
        else []
    )
    raw_offers_ar = (
        out.get("offers_ar")
        if isinstance(out, dict) and isinstance(out.get("offers_ar"), list)
        else (out.get("offers") if isinstance(out, dict) and isinstance(out.get("offers"), list) else [])
    )
    raw_offers_en = (
        out.get("offers_en")
        if isinstance(out, dict) and isinstance(out.get("offers_en"), list)
        else []
    )
    has_offers_field = isinstance(out, dict) and ("offers" in out or "offers_ar" in out)
    validation_input = (
        {"angles": raw_angles_ar, "offers": raw_offers_ar}
        if has_offers_field
        else (out if not isinstance(out, dict) else {k: v for k, v in out.items() if k != "offers_ar"})
    )
    validation = creative_checks.validate_creative_output(
        validation_input,
        state,
        approved_discounts=effective_discounts,
        constraints=effective_constraints,
    )
    offer_validation = {
        "passed": validation["passed"],
        "violations": list(validation["violations"]),
        "rejected_offers": list(validation["rejected_offers"]),
        "catalog_available": validation["catalog_available"],
        "approved_discounts_available": validation["approved_discounts_available"],
        "discounts_selected": validation["discounts_selected"],
    }
    valid_offers_ar = validation["valid_offers"]
    valid_offers_en: list = []
    if valid_offers_ar and raw_offers_en:
        if len(raw_offers_en) == len(raw_offers_ar):
            rejected_indices = {
                v["index"]
                for v in validation["violations"]
                if isinstance(v.get("index"), int)
            }
            valid_offers_en = [
                item for idx, item in enumerate(raw_offers_en) if idx not in rejected_indices
            ]
        else:
            en_check = creative_checks.validate_creative_offers(
                raw_offers_en,
                state,
                approved_discounts=effective_discounts,
                constraints=effective_constraints,
            )
            valid_offers_en = en_check["valid_offers"]

    out_check = guard.check_agent_output(out)
    findings = list(out_check["findings"])
    for key_label, items in (
        ("angles", raw_angles_ar),
        ("angles", raw_angles_en),
        ("offers", raw_offers_ar),
        ("offers", raw_offers_en),
    ):
        non_str = [a for a in items if not isinstance(a, str)]
        if non_str:
            nested_check = guard.check_agent_output(
                {key_label: [json.dumps(a, ensure_ascii=False) for a in non_str]}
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
        offer_validation["rejected_offers"] = list(raw_offers_ar) if raw_offers_ar else offer_validation["rejected_offers"]
        trace["offer_validation"] = offer_validation
        return {
            "angles": [],
            "offers": [],
            "angles_ar": [],
            "angles_en": [],
            "offers_ar": [],
            "offers_en": [],
            "trace": [trace],
            "cost": float(trace.get("cost_usd", 0.0)),
            "blocked": True,
            "offer_validation": offer_validation,
        }
    trace["offer_validation"] = offer_validation
    return {
        "angles": raw_angles_ar,
        "offers": valid_offers_ar,
        "angles_ar": raw_angles_ar,
        "angles_en": raw_angles_en,
        "offers_ar": valid_offers_ar,
        "offers_en": valid_offers_en,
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
