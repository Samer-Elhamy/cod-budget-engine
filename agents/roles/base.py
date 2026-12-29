"""Role steps via gateway."""

from __future__ import annotations

import json
from typing import Any

import kb
from agents import guard, number_guard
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
    raw_summary = state.get("summary") if isinstance(state, dict) else None
    safe_summary, summary_flags = guard.sanitize_untrusted_data(raw_summary, path="state.summary")
    safe_tools, tool_flags = guard.sanitize_untrusted_data(tool_results, path="tools")
    raw_meta = (
        {
            "ad_sets": [{"id": g.get("id"), "name": g.get("name")} for g in (state.get("ad_sets") or []) if isinstance(g, dict)],
            "products": [{"id": p.get("id"), "name": p.get("name")} for p in (state.get("products") or []) if isinstance(p, dict)],
        }
        if isinstance(state, dict) and (state.get("ad_sets") or state.get("products"))
        else None
    )
    safe_meta, meta_flags = (
        guard.sanitize_untrusted_data(raw_meta, path="state.metadata") if raw_meta is not None else (None, [])
    )
    injection_flags = summary_flags + tool_flags + meta_flags
    kb_enabled = role == "diagnostician" and kb.is_kb_enabled()
    kb_refs: list[dict[str, Any]] = []
    kb_flags: list[str] = []
    kb_chars = 0
    data_payload: dict[str, Any] = {"state_summary": safe_summary, "tools": safe_tools}
    if safe_meta is not None:
        data_payload["catalog"] = safe_meta
    if kb_enabled:
        kb_refs, kb_flags = kb.retrieve_for_agent(user_content, k=kb.MAX_RESULTS)
        injection_flags.extend(kb_flags)
        if kb_refs:
            # Qualitative supporting guidance only; deliberately NOT added to number_guard evidence.
            data_payload["kb_references"] = kb_refs
            kb_chars = len(json.dumps(kb_refs, ensure_ascii=False))
    messages = [
        {"role": "system", "content": load(prompt_file)},
        {"role": "user", "content": guard.wrap_untrusted(f"input:{role}", user_content)},
        {"role": "user", "content": guard.wrap_untrusted("state_and_tools", data_payload)},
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
    evidence = number_guard.build_evidence_index(
        tool_results=tool_results,
        state_summary=state.get("summary") if isinstance(state, dict) else None,
    )
    raw_parsed = parse_json_content(res.content)
    if isinstance(raw_parsed, (dict, list)):
        audited, report = number_guard.audit_structured(raw_parsed, evidence, role=role)
        cleaned_summary = json.dumps(audited, ensure_ascii=False)[:200]
        result_obj = audited if isinstance(audited, dict) else {"data": audited}
    else:
        report = number_guard.verify_text(res.content, evidence)
        cleaned_summary = report.cleaned_text[:200]
        result_obj = {"text": report.cleaned_text}

    trace = {
        "agent": role,
        "role": role,
        "step": "llm",
        "content_summary": cleaned_summary,
        "tokens_in": res.tokens["in"],
        "tokens_out": res.tokens["out"],
        "tokens_cached": int((res.tokens or {}).get("cached", 0)),
        "cached": res.cached,
        "model": res.model,
        "cost_usd": res.cost_usd,
        "replay_id": getattr(res, "replay_id", None),
        "number_flags": report.flags,
        "number_grounding": report.summary(),
        "injection_flags": injection_flags,
        "kb_enabled": kb_enabled,
        "kb_hits": len(kb_refs),
        "kb_chars": kb_chars,
        "kb_injection_flags": kb_flags,
    }
    return result_obj, trace