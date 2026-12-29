"""LangGraph-style team runner (simplified sequential graph)."""

from __future__ import annotations

import json
from typing import Any

from agents import d0, scoring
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
    tool_results: list[dict[str, Any]] = [
        metrics_summary(state),
        {
            "response_language_policy": (
                "Return all user-facing explanations in BOTH Arabic and English. "
                "For each cause provide evidence_ar and evidence_en. "
                "At the top level provide recommendation_ar and recommendation_en. "
                "Keep cause_id and numeric values identical across both languages. "
                "Do not invent metrics or claims during translation."
            )
        },
    ]
    try:
        plan = or_tools.plan_week(state, constraints)
        validation = plan.get("validator", {}) if isinstance(plan, dict) else {}
        if validation.get("passed") is True:
            tool_results.append({"plan_week": plan})
        else:
            # Do not pass rejected allocation amounts into model context.
            violations = validation.get("violations", [])
            safe_violations = [
                {
                    "code": str(v.get("code", "VALIDATION_FAILED")),
                    "message_ar": str(v.get("message_ar", "فشل التحقق من الخطة."))[:300],
                }
                for v in violations if isinstance(v, dict)
            ]
            tool_results.append({
                "plan_week_blocked": {
                    "status": "blocked",
                    "reason_ar": "تم حجب خطة Core لأنها لم تجتز التحقق من القيود.",
                    "violations": safe_violations,
                }
            })
    except RuntimeError as e:
        tool_results.append({"plan_week_error": str(e)})
    except Exception as e:
        tool_results.append({"plan_week_error": str(e)})

    pipe = pipeline_for_mode(route_mode(mode))
    merged: dict[str, Any] = {
        "causes_ranked": [],
        "recommendation_ar": "",
        "recommendation_en": "",
        "diagnosis_level": "root_cause",
    }
    replay_id: str | None = None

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
        if out.get("diagnosis_level") in ("symptom", "root_cause"):
            merged["diagnosis_level"] = out["diagnosis_level"]
        if "causes_ranked" in out:
            causes = out["causes_ranked"]
            for cause in causes:
                if isinstance(cause, dict) and not cause.get("evidence_en"):
                    cause["evidence_en"] = d0.CAUSE_EVIDENCE_EN.get(
                        str(cause.get("cause_id") or "unknown"),
                        d0.CAUSE_EVIDENCE_EN["unknown"],
                    )
            merged["causes_ranked"] = causes
        if out.get("recommendation_ar"):
            merged["recommendation_ar"] = out["recommendation_ar"]
        if out.get("recommendation_en"):
            merged["recommendation_en"] = out["recommendation_en"]
        if role == "critic":
            halting.confidence = 0.8 if out.get("ok", True) else 0.5
    if merged.get("causes_ranked"):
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
            "recommendation_en": "The message was blocked by the safety checks.",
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
        merged.setdefault("causes_ranked", d["causes_ranked"])
        merged.setdefault("recommendation_ar", d["recommendation_ar"])
        merged.setdefault("recommendation_en", d["recommendation_en"])
        merged["diagnosis_level"] = d["diagnosis_level"]
        numbers = d.get("numbers_from_code", numbers)

    return {
        "question": question,
        "causes_ranked": merged.get("causes_ranked", []),
        "diagnosis_level": merged.get("diagnosis_level", "root_cause"),
        "recommendation_ar": merged.get("recommendation_ar", ""),
        "recommendation_en": merged.get("recommendation_en", ""),
        "numbers_from_code": numbers,
        "agent_trace": trace,
        "tokens": tokens,
        "cost_usd": cost,
        "mode": mode_r,
        "replay_id": replay_id,
    }