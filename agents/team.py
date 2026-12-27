"""LangGraph-style team runner (simplified sequential graph)."""

from __future__ import annotations

import json
from typing import Any

from agents import d0, guard, scoring
from agents.guard import check as guard_check
from agents.halting import TeamHalting
from agents.orchestrator import pipeline_for_mode, route_mode
from agents.roles.base import run_agent_step
from agents.tools import metrics_summary
from agents.tools import or_tools as or_tools

try:
    from langgraph.graph import END, StateGraph
except ImportError:
    StateGraph = None  # type: ignore[misc, assignment]
    END = None


def _run_linear_team(
    question: str,
    state: dict[str, Any],
    mode: str,
    tenant_id: str | None,
    constraints: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, int], float, str | None]:
    halting = TeamHalting()
    trace: list[dict[str, Any]] = []
    tool_results: list[dict[str, Any]] = [metrics_summary(state)]
    try:
        tool_results.append({"plan_week": or_tools.plan_week(state, constraints)})
    except RuntimeError as e:
        tool_results.append({"plan_week_error": str(e)})
    except Exception as e:
        tool_results.append({"plan_week_error": str(e)})

    pipe = pipeline_for_mode(route_mode(mode))
    merged: dict[str, Any] = {"causes_ranked": [], "recommendation_ar": ""}
    replay_id: str | None = None
    security_rejected = False

    for role in pipe:
        if halting.should_stop():
            break
        pf = {
            "diagnostician": "diagnostician.txt",
            "analyst": "analyst.txt",
            "critic": "critic.txt",
        }[role]
        user = question if role == "diagnostician" else json.dumps(merged, ensure_ascii=False)
        out, tr = run_agent_step(role, user, state, tool_results, tenant_id, pf)
        trace.append(tr)
        halting.record_tokens(tr["tokens_in"], tr["tokens_out"])

        # Block inter-agent prompt injection / secret leakage before forwarding to the next role.
        out_check = guard.check_agent_output(out)
        if not out_check["safe"]:
            tr["output_injection_flags"] = out_check["findings"]
            security_rejected = True
            halting.confidence = 0.0
            break

        if role == "critic":
            # Fail closed: accept only when ok is explicitly boolean True.
            if out.get("ok") is not True:
                tr["critic_rejected"] = True
                tr["critic_issues"] = list(out.get("issues") or [])
                if "ok" not in out or not isinstance(out.get("ok"), bool):
                    tr["critic_invalid_response"] = True
                security_rejected = True
                halting.confidence = 0.0
                break
            halting.confidence = 0.8
            continue

        if "causes_ranked" in out:
            merged["causes_ranked"] = out["causes_ranked"]
        if out.get("recommendation_ar"):
            merged["recommendation_ar"] = out["recommendation_ar"]

    if security_rejected:
        merged = {"causes_ranked": [], "recommendation_ar": ""}
    elif merged.get("causes_ranked"):
        halting.confidence = max(halting.confidence, scoring.consensus_from_causes(merged["causes_ranked"]))

    tokens = {"in": 0, "out": 0, "cached": 0}
    cost = 0.0
    for t in trace:
        tokens["in"] += t.get("tokens_in", 0)
        tokens["out"] += t.get("tokens_out", 0)
        if t.get("cached"):
            tokens["cached"] += t.get("tokens_in", 0) + t.get("tokens_out", 0)
        cost += t.get("cost_usd", 0.0)
    return merged, trace, tokens, cost, replay_id


def run_team(
    question: str,
    state: dict[str, Any],
    mode: str = "s",
    tenant_id: str | None = None,
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    g = guard_check(question)
    if not g["safe"]:
        return {
            "blocked": True,
            "guard": g,
            "question": question,
            "causes_ranked": [],
            "recommendation_ar": "تم حظر الرسالة لأسباب أمنية.",
            "numbers_from_code": metrics_summary(state),
            "agent_trace": [],
            "tokens": {"in": 0, "out": 0, "cached": 0},
            "cost_usd": 0.0,
            "mode": route_mode(mode),
        }

    mode_r = route_mode(mode)
    if mode_r == "d0":
        d = d0.diagnose(question, state)
        return {
            "question": question,
            **d,
            "agent_trace": [
                {
                    "agent": "d0",
                    "role": "rules",
                    "step": "diagnose",
                    "content_summary": d["recommendation_ar"][:120],
                    "tokens_in": 0,
                    "tokens_out": 0,
                    "cached": False,
                    "model": "d0",
                    "cost_usd": 0.0,
                }
            ],
            "tokens": {"in": 0, "out": 0, "cached": 0},
            "cost_usd": 0.0,
            "mode": "d0",
        }

    merged, trace, tokens, cost, replay_id = _run_linear_team(
        question, state, mode_r, tenant_id, constraints
    )
    numbers = metrics_summary(state)
    for tr in trace:
        if tr.get("number_flags"):
            merged["_number_flags"] = tr["number_flags"]
    if not merged.get("causes_ranked"):
        d = d0.diagnose(question, state)
        merged["causes_ranked"] = d["causes_ranked"]
        merged["recommendation_ar"] = d["recommendation_ar"]
        numbers = d.get("numbers_from_code", numbers)

    return {
        "question": question,
        "causes_ranked": merged.get("causes_ranked", []),
        "recommendation_ar": merged.get("recommendation_ar", ""),
        "numbers_from_code": numbers,
        "agent_trace": trace,
        "tokens": tokens,
        "cost_usd": cost,
        "mode": mode_r,
        "replay_id": replay_id,
    }