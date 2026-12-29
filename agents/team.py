"""LangGraph-style team runner (simplified sequential graph)."""

from __future__ import annotations

import json
from typing import Any

from agents import d0, guard, scoring, taxonomy
from agents.guard import check as guard_check
from agents.halting import TeamHalting
from agents.orchestrator import pipeline_for_level, pipeline_for_mode, route_mode
from agents.roles.base import run_agent_step
from agents.tools import metrics_summary
from agents.tools import or_tools as or_tools

try:
    from langgraph.graph import END, StateGraph
except ImportError:
    StateGraph = None  # type: ignore[misc, assignment]
    END = None


_NO_EARLY_HALT_REASONS = frozenset(
    {
        "validator_violation",
        "history_validator_failed",
        "anomaly",
        "non_finite_kpi",
        "invalid_kpi",
        "severe_profit_drop",
        "material_negative_profit",
    }
)


def _run_linear_team(
    question: str,
    state: dict[str, Any],
    mode: str,
    tenant_id: str | None,
    constraints: dict[str, Any] | None,
    *,
    pipe_override: tuple[str, ...] | None = None,
    halting_min_consensus: float | None = None,
    allow_early_halt: bool = True,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, int], float, str | None, list[str]]:
    halting = TeamHalting(min_consensus=halting_min_consensus) if halting_min_consensus is not None else TeamHalting()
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

    pipe = pipe_override if pipe_override is not None else pipeline_for_mode(route_mode(mode))
    merged: dict[str, Any] = {
        "causes_ranked": [],
        "recommendation_ar": "",
        "recommendation_en": "",
        "diagnosis_level": "root_cause",
    }
    replay_id: str | None = None
    security_rejected = False
    rejected_cause_ids: list[str] = []

    for role in pipe:
        if allow_early_halt and halting.should_stop():
            if trace:
                trace[-1]["halting_stopped_early"] = True
                trace[-1]["halting_confidence"] = round(halting.confidence, 4)
            break
        pf = {
            "diagnostician": "diagnostician.txt",
            "analyst": "analyst.txt",
            "critic": "critic.txt",
        }[role]
        user = question if role == "diagnostician" else json.dumps(merged, ensure_ascii=False)
        out, tr = run_agent_step(role, user, state, tool_results, tenant_id, pf)
        trace.append(tr)
        if tr.get("replay_id"):
            replay_id = str(tr["replay_id"])
        halting.record_tokens(tr["tokens_in"], tr["tokens_out"])

        # Block inter-agent prompt injection / secret leakage before forwarding to the next role.
        out_check = guard.check_agent_output(out)
        if not out_check["safe"]:
            tr["output_injection_flags"] = out_check["findings"]
            tr["security_rejected"] = True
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
                tr["security_rejected"] = True
                security_rejected = True
                halting.confidence = 0.0
                break
            halting.confidence = max(halting.confidence, 0.8)
            continue

        if out.get("diagnosis_level") in ("symptom", "root_cause"):
            merged["diagnosis_level"] = out["diagnosis_level"]
        if "causes_ranked" in out:
            raw_by_id = {
                str(item.get("cause_id") or "").strip(): item
                for item in (out["causes_ranked"] if isinstance(out["causes_ranked"], list) else [])
                if isinstance(item, dict)
            }
            valid_causes, rejected_ids = taxonomy.enforce_fixed_taxonomy(out["causes_ranked"])
            for cause in valid_causes:
                raw_item = raw_by_id.get(cause["cause_id"], {})
                en_text = str(raw_item.get("evidence_en") or "").strip()
                cause["evidence_en"] = en_text or d0.CAUSE_EVIDENCE_EN.get(
                    cause["cause_id"],
                    d0.CAUSE_EVIDENCE_EN["unknown"],
                )
            if rejected_ids:
                tr["rejected_cause_ids"] = rejected_ids
                rejected_cause_ids.extend(rejected_ids)
            if valid_causes:
                merged["causes_ranked"] = valid_causes
            elif rejected_ids and not merged.get("causes_ranked"):
                # Explicitly mark unapproved LLM causes as unknown only when no valid cause exists yet.
                unk = taxonomy.unknown_diagnosis_entry()
                unk["evidence_en"] = d0.CAUSE_EVIDENCE_EN["unknown"]
                merged["causes_ranked"] = [unk]
        if out.get("recommendation_ar"):
            merged["recommendation_ar"] = out["recommendation_ar"]
        if out.get("recommendation_en"):
            merged["recommendation_en"] = out["recommendation_en"]

        # Update consensus after each agent so TeamHalting can stop early when justified.
        if merged.get("causes_ranked"):
            has_only_unknown = all(c.get("cause_id") == taxonomy.UNKNOWN_CAUSE_ID for c in merged["causes_ranked"])
            if not has_only_unknown:
                halting.confidence = max(
                    halting.confidence,
                    scoring.consensus_from_causes(merged["causes_ranked"]),
                )
        tr["halting_confidence"] = round(halting.confidence, 4)

    if security_rejected:
        merged = {
            "causes_ranked": [],
            "recommendation_ar": "",
            "recommendation_en": "",
            "diagnosis_level": "root_cause",
        }

    tokens = {"in": 0, "out": 0, "cached": 0}
    cost = 0.0
    for t in trace:
        tokens["in"] += t.get("tokens_in", 0)
        tokens["out"] += t.get("tokens_out", 0)
        cached_tok = int(t.get("tokens_cached", 0) or 0)
        if cached_tok:
            tokens["cached"] += cached_tok
        elif t.get("cached"):
            tokens["cached"] += t.get("tokens_in", 0) + t.get("tokens_out", 0)
        cost += t.get("cost_usd", 0.0)
    return merged, trace, tokens, cost, replay_id, rejected_cause_ids


def run_team(
    question: str,
    state: dict[str, Any],
    mode: str = "s",
    tenant_id: str | None = None,
    constraints: dict[str, Any] | None = None,
    *,
    auto_escalate: bool = False,
    decision: dict[str, Any] | None = None,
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

    if auto_escalate:
        match = taxonomy.match_predefined_case(question, state)
        triage = taxonomy.classify_escalation(question, state, match, decision=decision)
        level = triage["level"]
        triage_entry: dict[str, Any] = {
            "agent": "triage",
            "role": "triage",
            "step": "route",
            "content_summary": f"escalation={level} source={triage['matched_source']}",
            "escalation_level": level,
            "triage_reasons": triage["reasons"],
            "matched_source": triage["matched_source"],
            "diagnostic_signals": match["diagnostic_signals"],
            "kb_doc_ids": triage["kb_doc_ids"],
            "kb_kinds": triage["kb_kinds"],
            "l0_eligible_kb_doc_ids": triage["l0_eligible_kb_doc_ids"],
            "agents_planned": triage["agents_planned"],
            "tokens_in": 0,
            "tokens_out": 0,
            "cached": False,
            "model": "triage",
            "cost_usd": 0.0,
        }
        if level == "L0":
            unk = taxonomy.unknown_diagnosis_entry()
            unk["evidence_en"] = d0.CAUSE_EVIDENCE_EN["unknown"]
            unk["label_level"] = d0.D0_LABEL_LEVEL
            return {
                "question": question,
                "causes_ranked": [unk],
                "diagnosis_level": d0.D0_LABEL_LEVEL,
                "recommendation_ar": match["recommendation_ar"]
                or "لا توجد إشارة شديدة تستدعي تشغيل الوكلاء؛ راجع بيانات المتجر.",
                "recommendation_en": d0.CAUSE_EVIDENCE_EN["unknown"],
                "numbers_from_code": match["numbers_from_code"],
                "agent_trace": [triage_entry],
                "tokens": {"in": 0, "out": 0, "cached": 0},
                "cost_usd": 0.0,
                "mode": taxonomy.mode_for_level(level),
            }

        pipe = pipeline_for_level(level)
        allow_early_halt = level != "L3" and not any(r in _NO_EARLY_HALT_REASONS for r in triage["reasons"])
        merged, trace, tokens, cost, replay_id, rejected_ids = _run_linear_team(
            question,
            state,
            taxonomy.mode_for_level(level),
            tenant_id,
            constraints,
            pipe_override=pipe,
            allow_early_halt=allow_early_halt,
        )
        numbers = match["numbers_from_code"]
        if rejected_ids:
            triage_entry["rejected_cause_ids"] = rejected_ids
        if not merged.get("causes_ranked"):
            unk = taxonomy.unknown_diagnosis_entry()
            unk["evidence_en"] = d0.CAUSE_EVIDENCE_EN["unknown"]
            merged["causes_ranked"] = [unk]
            if not merged.get("recommendation_ar"):
                merged["recommendation_ar"] = match["recommendation_ar"] or "لم يُحدد سبب جذري معتمد؛ راجع البيانات."
            if not merged.get("recommendation_en"):
                merged["recommendation_en"] = "No approved root cause was identified. Review the source data."
        for cause in merged["causes_ranked"]:
            if isinstance(cause, dict) and not cause.get("evidence_en"):
                cause["evidence_en"] = d0.CAUSE_EVIDENCE_EN.get(
                    str(cause.get("cause_id") or "unknown"),
                    d0.CAUSE_EVIDENCE_EN["unknown"],
                )
        for tr in trace:
            if tr.get("number_flags"):
                merged["_number_flags"] = tr["number_flags"]
        return {
            "question": question,
            "causes_ranked": merged["causes_ranked"],
            "diagnosis_level": merged.get("diagnosis_level", "root_cause"),
            "recommendation_ar": merged.get("recommendation_ar", ""),
            "recommendation_en": merged.get("recommendation_en", ""),
            "numbers_from_code": numbers,
            "agent_trace": [triage_entry, *trace],
            "tokens": tokens,
            "cost_usd": cost,
            "mode": taxonomy.mode_for_level(level),
            "replay_id": replay_id,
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

    raw_summary = state.get("summary") if isinstance(state, dict) and isinstance(state.get("summary"), dict) else {}
    raw_history = state.get("history") if isinstance(state, dict) and isinstance(state.get("history"), list) else None
    explicit_no_halt = (
        taxonomy.trigger.has_validator_failure(decision)
        or bool(raw_summary.get("anomalies"))
        or bool(taxonomy.trigger.non_finite_kpis(raw_summary))
        or bool(taxonomy.trigger.invalid_kpis(raw_summary))
        or taxonomy._is_severe_profit_drop(raw_summary)
        or taxonomy._is_material_negative_profit(raw_summary)
        or bool(raw_history and any(h.get("validator_failed") for h in raw_history[-3:] if isinstance(h, dict)))
    )
    merged, trace, tokens, cost, replay_id, _rejected_ids = _run_linear_team(
        question, state, mode_r, tenant_id, constraints, allow_early_halt=not explicit_no_halt
    )
    numbers = metrics_summary(state)
    for tr in trace:
        if tr.get("number_flags"):
            merged["_number_flags"] = tr["number_flags"]
    if not merged.get("causes_ranked"):
        d = d0.diagnose(question, state)
        merged["causes_ranked"] = d["causes_ranked"]
        merged["recommendation_ar"] = d["recommendation_ar"]
        merged["recommendation_en"] = d["recommendation_en"]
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