"""Role steps via gateway."""

from __future__ import annotations

import json
from typing import Any

from agents import number_guard
from agents.prompts import load
from gateway.client import CompletionRequest, get_gateway, parse_json_content


def run_agent_step(
    role: str,
    user_content: str,
    state: dict[str, Any],
    tool_results: list[dict[str, Any]],
    tenant_id: str | None,
    prompt_file: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    gw = get_gateway()
    messages = [
        {"role": "system", "content": load(prompt_file)},
        {"role": "user", "content": user_content},
        {"role": "user", "content": json.dumps({"state_summary": state.get("summary"), "tools": tool_results}, ensure_ascii=False)},
    ]
    res = gw.complete(
        CompletionRequest(
            messages=messages,
            tenant_id=tenant_id,
            state=state,
            question=user_content,
            skip_voi=True,
        )
    )
    parsed = parse_json_content(res.content)
    flags: list[str] = []
    if isinstance(parsed, dict):
        cleaned = res.content
    else:
        allowed = number_guard.collect_allowed_numbers(tool_results)
        cleaned, flags = number_guard.audit_numbers(res.content, allowed)
        parsed = parse_json_content(cleaned) or {"text": cleaned}
    trace = {
        "agent": role,
        "role": role,
        "step": "llm",
        "content_summary": cleaned[:200],
        "tokens_in": res.tokens["in"],
        "tokens_out": res.tokens["out"],
        "cached": res.cached,
        "model": res.model,
        "cost_usd": res.cost_usd,
        "number_flags": flags,
    }
    return parsed if isinstance(parsed, dict) else {"data": parsed}, trace