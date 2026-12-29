"""Reproducible diagnosis evaluation harness on known development causes only.

Rules enforced by design:
- Loads ONLY ``sim/causes_known.json`` (never opens sealed or independent sets).
- Snapshot weeks are pre-committed in ``LOCKED_SNAPSHOT_WEEKS`` before running.
- Evaluates D0, S, and S+ (plus optional ``auto_escalate`` L0-L3 triage) on
  identical CRN snapshots and seeds.
- D0's contract is symptom detection (``diagnosis_level="symptom"``). Simulator
  labels are root causes. ``build_report()`` and ``contract_evaluation`` mark
  root-cause and symptom accuracy as ``NOT_EVALUABLE`` (never reporting the
  taxonomy mismatch as a misleading numeric zero).
- Supports ``execution_mode`` in ``{"mock", "replay", "real"}`` with fail-closed
  semantics:
  - ``mock``: offline ``fake/text-gen``; marks S/S+ accuracy as
    ``NOT_EVALUABLE_IN_MOCK`` with ``real_tokens=None`` and ``real_cost_usd=None``.
  - ``replay``: fails closed if a replay fixture is missing (recorded in
    ``failures_and_exceptions``, never replaced with fake output).
  - ``real``: verifies real provider configuration via ``GatewayConfig.from_env()``
    before running and fails closed if missing; records real token/cost usage.
- Reports auto-escalation L0-L3 distribution, taxonomy compliance, KB on/off
  retrieval telemetry, early-halting metrics, and replay ID coverage.
- Saves output outside the repository (default under ``/tmp``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

KNOWN_CAUSES_PATH = ROOT / "sim" / "causes_known.json"
CONTROL_CASE_ID = "__no_cause_control__"
CONTROL_SENTINEL_CAUSE_ID = "__no_cause_control__"
DEFAULT_OUT_PATH = Path("/tmp/cod_eval_known_mock.json")
DEFAULT_QUESTION_AR = "لماذا انخفض الربح هذا الأسبوع؟ تشخيص cause"
DEFAULT_SEEDS = (42, 43, 44)
DEFAULT_MODES = ("d0", "s", "s_plus")
EXECUTION_MODES = ("mock", "replay", "real")

# Pre-committed snapshot weeks locked BEFORE running evaluation.
# Each known cause uses the midpoint of [start_week, min(end_week, 11)].
# Snapshot is captured at policy week_idx = snapshot_week + 1 so snapshot_week
# is the latest completed week inside state["history"].
LOCKED_SNAPSHOT_WEEKS: dict[str, int] = {
    "creative_fatigue": 8,       # active weeks 6..10
    "courier_delay_refusal": 6,  # active weeks 4..8
    "competitor_discount": 7,    # active weeks 5..9
    "size_stockout_pressure": 9, # active weeks 7..11
    "tracking_break": 4,         # active weeks 3..5
    "price_change": 10,          # active weeks 8..12
    CONTROL_CASE_ID: 6,          # neutral mid-horizon control week
}

D0_DIAGNOSIS_LABELS: tuple[str, ...] = (
    "reject_rate_up",
    "profit_drop",
    "low_roas",
    "cash_pressure",
    "unknown",
)

TAXONOMY_WARNING: dict[str, str] = {
    "strict_status": "not_comparable_without_validated_mapping",
    "reason": (
        "Simulator root-cause IDs and D0 metric-symptom IDs use different "
        "taxonomies. A validated cause-to-symptom mapping and scenario "
        "fixtures are required before treating strict exact-ID scores as "
        "root-cause accuracy; proxy mappings are kept separate."
    ),
}

# Documented read-only symptom-level proxy map (does NOT alter d0.py).
# Coarse/ambiguous symptoms (profit_drop, low_roas, cash_pressure, unknown)
# are intentionally left unmapped (None) so accuracy is never inflated.
D0_PROXY_CAUSE_MAP: dict[str, str | None] = {
    "reject_rate_up": "courier_delay_refusal",
    "profit_drop": None,
    "low_roas": None,
    "cash_pressure": None,
    "unknown": None,
}

MOCK_LIMITATIONS: list[str] = [
    "Executed strictly in offline MOCK mode using fake/text-gen.",
    "Fake provider returns fixed/generic responses unrelated to store KPIs or root causes.",
    "S and S+ diagnostic accuracy is NOT_EVALUABLE_IN_MOCK and reported as null.",
    "Token estimates in mock_diagnostics use len//4 approximations, not real provider tokenization.",
    "real_tokens and real_cost_usd are null because no real LLM provider was called.",
    "Known development causes only (sim/causes_known.json); sealed/independent evaluation not run.",
    "D0 flags any week-over-week profit decrease, so control runs can raise profit_drop from noise.",
]


@contextmanager
def _temp_env(overrides: dict[str, str | None]) -> Iterator[None]:
    prev: dict[str, str | None] = {k: os.environ.get(k) for k in overrides}
    try:
        for k, v in overrides.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        yield
    finally:
        for k, v in prev.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


BUDGET_LIMITATIONS: list[str] = [
    "Actual provider cost and tokens are reported only after each request completes; "
    "a single in-flight request can exceed the remaining global budget if its actual usage exceeds the preflight estimate.",
    "Preflight reservation uses the explicit reserve if provided, or the maximum observed per-run usage from prior executed runs.",
    "Mock-mode token budget checks use len//4 estimated tokens (not real provider tokenization).",
]


def _validate_optional_non_negative_float(name: str, val: float | None) -> float | None:
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)) or float(val) < 0.0:
        raise ValueError(f"{name} must be a finite non-negative number, got {val!r}")
    return float(val)


def _validate_optional_non_negative_int(name: str, val: int | None) -> int | None:
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {val!r}")
    return int(val)


@dataclass
class EvalBudgetTracker:
    """Cumulative global budget across all cases, seeds, and modes (never resets)."""

    max_cost_usd: float | None = None
    max_tokens: int | None = None
    reserve_cost_usd: float | None = None
    reserve_tokens: int | None = None
    spent_cost_usd: float = 0.0
    spent_tokens: int = 0
    max_observed_cost_usd: float = 0.0
    max_observed_tokens: int = 0
    stopped_early: bool = False
    stop_reason: str | None = None
    executed_runs: int = 0
    skipped_runs: int = 0
    limitations: list[str] = field(default_factory=lambda: list(BUDGET_LIMITATIONS))

    def remaining_cost_usd(self) -> float | None:
        if self.max_cost_usd is None:
            return None
        return max(0.0, self.max_cost_usd - self.spent_cost_usd)

    def remaining_tokens(self) -> int | None:
        if self.max_tokens is None:
            return None
        return max(0, self.max_tokens - self.spent_tokens)

    def next_cost_reserve(self) -> float:
        if self.reserve_cost_usd is not None:
            return self.reserve_cost_usd
        return self.max_observed_cost_usd

    def next_token_reserve(self) -> int:
        if self.reserve_tokens is not None:
            return self.reserve_tokens
        return self.max_observed_tokens

    def can_schedule(self, *, uses_llm: bool) -> bool:
        """Check before launching a run; D0 (zero tokens/$0) is never blocked."""
        if self.stopped_early:
            return False
        if not uses_llm:
            return True
        if self.max_cost_usd is not None:
            rem_cost = self.max_cost_usd - self.spent_cost_usd
            if rem_cost <= 0.0 or (
                self.next_cost_reserve() > 0.0 and rem_cost + 1e-12 < self.next_cost_reserve()
            ):
                self.stopped_early = True
                self.stop_reason = (
                    f"global max_cost_usd ({self.max_cost_usd:.6f}) exhausted or insufficient for preflight reserve "
                    f"(spent={self.spent_cost_usd:.6f}, reserve={self.next_cost_reserve():.6f})"
                )
                return False
        if self.max_tokens is not None:
            rem_tok = self.max_tokens - self.spent_tokens
            if rem_tok <= 0 or (
                self.next_token_reserve() > 0 and rem_tok < self.next_token_reserve()
            ):
                self.stopped_early = True
                self.stop_reason = (
                    f"global max_tokens ({self.max_tokens}) exhausted or insufficient for preflight reserve "
                    f"(spent={self.spent_tokens}, reserve={self.next_token_reserve()})"
                )
                return False
        return True

    def record(self, *, cost_usd: float, tokens: int) -> None:
        c = max(0.0, float(cost_usd))
        t = max(0, int(tokens))
        self.executed_runs += 1
        self.spent_cost_usd += c
        self.spent_tokens += t
        if c > self.max_observed_cost_usd:
            self.max_observed_cost_usd = c
        if t > self.max_observed_tokens:
            self.max_observed_tokens = t
        if not self.stopped_early:
            if self.max_cost_usd is not None and self.spent_cost_usd >= self.max_cost_usd:
                self.stopped_early = True
                self.stop_reason = (
                    f"global max_cost_usd ({self.max_cost_usd:.6f}) reached after run "
                    f"(spent={self.spent_cost_usd:.6f})"
                )
            elif self.max_tokens is not None and self.spent_tokens >= self.max_tokens:
                self.stopped_early = True
                self.stop_reason = (
                    f"global max_tokens ({self.max_tokens}) reached after run "
                    f"(spent={self.spent_tokens})"
                )

    def to_summary(self) -> dict[str, Any]:
        return {
            "max_cost_usd": self.max_cost_usd,
            "max_tokens": self.max_tokens,
            "reserve_cost_usd_per_run": self.reserve_cost_usd,
            "reserve_tokens_per_run": self.reserve_tokens,
            "spent_cost_usd": round(self.spent_cost_usd, 8),
            "spent_tokens": self.spent_tokens,
            "remaining_cost_usd": (
                round(self.remaining_cost_usd(), 8) if self.remaining_cost_usd() is not None else None
            ),
            "remaining_tokens": self.remaining_tokens(),
            "stopped_early": self.stopped_early,
            "stop_reason": self.stop_reason,
            "executed_runs": self.executed_runs,
            "skipped_runs": self.skipped_runs,
            "limitations": list(self.limitations),
        }


def _env_for_execution_mode(
    execution_mode: str,
    kb_enabled: bool | None,
    *,
    budget: EvalBudgetTracker | None = None,
) -> dict[str, str | None]:
    if execution_mode not in EXECUTION_MODES:
        raise ValueError(f"Unsupported execution_mode={execution_mode!r}; expected one of {EXECUTION_MODES}")
    env: dict[str, str | None] = {}
    if execution_mode == "mock":
        env["GATEWAY_FAKE_ONLY"] = "1"
        env["GATEWAY_MODE"] = "fake"
        env["GATEWAY_REPLAY"] = "0"
        env["GATEWAY_REPLAY_MODE"] = "0"
    elif execution_mode == "replay":
        env["GATEWAY_FAKE_ONLY"] = "0"
        env["GATEWAY_MODE"] = "replay"
        env["GATEWAY_REPLAY"] = "1"
        env["GATEWAY_REPLAY_MODE"] = "1"
        env["GATEWAY_ENABLE_REPLAY"] = "1"
    else:  # real
        env["GATEWAY_FAKE_ONLY"] = None
        env["GATEWAY_MODE"] = "real"
        env["GATEWAY_REPLAY"] = "0"
        env["GATEWAY_REPLAY_MODE"] = "0"
        env["GATEWAY_ENABLE_REPLAY"] = "1"
    if kb_enabled is not None:
        env["COD_KB_ENABLED"] = "1" if kb_enabled else "0"
    if budget is not None:
        rem_cost = budget.remaining_cost_usd()
        if rem_cost is not None:
            raw_gw_cost = os.environ.get("GATEWAY_MAX_COST_USD")
            gw_cost = float(raw_gw_cost) if raw_gw_cost is not None else 1.0
            eff_cost = min(gw_cost, rem_cost)
            env["GATEWAY_MAX_COST_USD"] = str(eff_cost)
            raw_gw_tenant = os.environ.get("GATEWAY_MAX_TENANT_COST_USD")
            gw_tenant = float(raw_gw_tenant) if raw_gw_tenant is not None else 10.0
            env["GATEWAY_MAX_TENANT_COST_USD"] = str(min(gw_tenant, rem_cost))
        rem_tok = budget.remaining_tokens()
        if rem_tok is not None:
            raw_gw_tok = os.environ.get("GATEWAY_MAX_TOKENS")
            gw_tok = int(raw_gw_tok) if raw_gw_tok is not None else 50_000
            env["GATEWAY_MAX_TOKENS"] = str(min(gw_tok, rem_tok))
    return env


def _verify_real_gateway_config() -> dict[str, Any]:
    """Fail closed before executing ``execution_mode='real'`` without real credentials."""
    from gateway.config import GatewayConfig

    cfg = GatewayConfig.from_env()
    if cfg.fake_only:
        raise RuntimeError("execution_mode='real' requires a non-fake LLM provider configuration.")
    non_fake_models = [m for m in cfg.models if not str(m).startswith("fake/")]
    if not non_fake_models:
        raise RuntimeError("execution_mode='real' requires at least one non-fake model in GATEWAY_MODELS.")
    return {"models": non_fake_models, "replay_dir": cfg.replay_dir, "ledger_dir": cfg.ledger_dir}


def load_known_causes(path: Path = KNOWN_CAUSES_PATH) -> list[dict[str, Any]]:
    """Load non-sealed known development causes from ``sim/causes_known.json``."""
    resolved = path.resolve()
    if "sealed" in resolved.name.lower():
        raise ValueError(f"Refusing to load sealed cause file: {resolved}")
    if not resolved.is_file():
        raise FileNotFoundError(f"Known causes file not found: {resolved}")
    data = json.loads(resolved.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Expected a JSON list of known causes")
    return [c for c in data if isinstance(c, dict) and not c.get("sealed", False) and c.get("id")]


def score_set(pred_ids: list[str], truth_ids: list[str]) -> dict[str, Any]:
    """Backwards-compatible set metrics: precision, recall, hit_top1."""
    if not truth_ids:
        return {"precision": 0.0, "recall": 0.0, "hit_top1": False}
    pred_set = set(pred_ids)
    truth_set = set(truth_ids)
    tp = len(pred_set & truth_set)
    prec = tp / len(pred_set) if pred_set else 0.0
    rec = tp / len(truth_set) if truth_set else 0.0
    hit = bool(pred_ids and pred_ids[0] in truth_set)
    return {"precision": round(prec, 3), "recall": round(rec, 3), "hit_top1": hit}


def validate_proxy_cause_map(
    mapping: dict[str, str | None],
    *,
    allowed_symptoms: frozenset[str] | None = None,
    approved_causes: frozenset[str] | None = None,
) -> list[str]:
    """Validate that a symptom-to-root-cause proxy map stays strictly separated.

    Rules enforced without altering the approved taxonomy:
    - Keys must be known D0 symptom labels (or ``"unknown"``), never root-cause IDs.
    - ``"unknown"`` must always map to ``None``.
    - Non-``None`` targets must belong strictly to ``taxonomy.APPROVED_ROOT_CAUSE_IDS``
      (never symptom labels, ``"unknown"``, or invented IDs).
    """
    from agents import taxonomy

    symptoms = allowed_symptoms if allowed_symptoms is not None else taxonomy.D0_SYMPTOM_SIGNALS
    causes = approved_causes if approved_causes is not None else taxonomy.APPROVED_ROOT_CAUSE_IDS
    errors: list[str] = []
    if not isinstance(mapping, dict):
        return ["Proxy cause map must be a dict."]
    for key, target in mapping.items():
        if key not in symptoms and key != taxonomy.UNKNOWN_CAUSE_ID:
            errors.append(f"Invalid symptom key in proxy map: {key!r}")
        if key == taxonomy.UNKNOWN_CAUSE_ID and target is not None:
            errors.append(f"'unknown' must map to None, got {target!r}")
        if target is None:
            continue
        if not isinstance(target, str) or not target.strip():
            errors.append(f"Invalid target for {key!r}: {target!r}")
        elif target in symptoms:
            errors.append(f"Target for {key!r} cannot be a symptom label: {target!r}")
        elif target == taxonomy.UNKNOWN_CAUSE_ID:
            errors.append(f"Target for {key!r} cannot be 'unknown'")
        elif target not in causes:
            errors.append(f"Target for {key!r} is not an approved root-cause ID: {target!r}")
    return errors


def _classify_prediction_ids(raw_ids: list[str]) -> dict[str, list[str]]:
    """Split predicted IDs into approved root causes, symptom signals, and unapproved IDs."""
    from agents import taxonomy

    approved: list[str] = []
    symptoms: list[str] = []
    unapproved: list[str] = []
    for cid in raw_ids:
        if cid in taxonomy.APPROVED_ROOT_CAUSE_IDS:
            approved.append(cid)
        elif cid in taxonomy.D0_SYMPTOM_SIGNALS:
            symptoms.append(cid)
        elif cid != taxonomy.UNKNOWN_CAUSE_ID:
            unapproved.append(cid)
    return {
        "approved_root_cause_ids": approved,
        "symptom_signal_ids": symptoms,
        "unapproved_prediction_ids": unapproved,
    }


def map_d0_proxy_ids(
    raw_pred_ids: list[str],
    *,
    proxy_map: dict[str, str | None] | None = None,
) -> list[str]:
    """Map D0 symptom labels via validated ``proxy_map`` (dropping unmapped labels)."""
    mapping = D0_PROXY_CAUSE_MAP if proxy_map is None else proxy_map
    errs = validate_proxy_cause_map(mapping)
    if errs:
        raise ValueError("Invalid D0 proxy cause map: " + "; ".join(errs))
    mapped: list[str] = []
    for cid in raw_pred_ids:
        target = mapping.get(cid)
        if target and target not in mapped:
            mapped.append(target)
    return mapped


def _ranking_metrics(pred_ids: list[str], truth_ids: list[str]) -> dict[str, Any]:
    truth_set = set(truth_ids)
    if not truth_set:
        return {"hit_at_1": None, "hit_at_3": None, "precision": None, "recall": None, "f1": None, "mrr": None}
    pred_set = set(pred_ids)
    tp = len(pred_set & truth_set)
    prec = tp / len(pred_set) if pred_set else 0.0
    rec = tp / len(truth_set)
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    hit1 = 1.0 if (pred_ids and pred_ids[0] in truth_set) else 0.0
    hit3 = 1.0 if any(pid in truth_set for pid in pred_ids[:3]) else 0.0
    rr = 0.0
    for idx, pid in enumerate(pred_ids, start=1):
        if pid in truth_set:
            rr = 1.0 / idx
            break
    return {
        "hit_at_1": hit1,
        "hit_at_3": hit3,
        "precision": prec,
        "recall": rec,
        "f1": f1,
        "mrr": rr,
    }


def _avg(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def _snapshot_hash(state: dict[str, Any]) -> str:
    payload = json.dumps(state, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def build_case_snapshot(case_id: str, seed: int, snapshot_week: int) -> dict[str, Any]:
    """Generate a reproducible CRN snapshot where ``snapshot_week`` is the latest history week."""
    from core.baselines import plan_baseline_a
    from sim.config import SimConfig
    from sim.runner import run_policy

    active_ids = [CONTROL_SENTINEL_CAUSE_ID] if case_id == CONTROL_CASE_ID else [case_id]
    cfg = SimConfig(seed=seed, weeks=snapshot_week + 2, active_cause_ids=active_ids)
    captured: dict[str, Any] = {}

    def _capture_policy(state: dict[str, Any], week_idx: int) -> dict[str, Any]:
        if week_idx == snapshot_week + 1:
            captured["state"] = state
        return plan_baseline_a(state)

    result = run_policy(_capture_policy, seed=seed, weeks=snapshot_week + 2, config=cfg)
    if "state" not in captured:
        raise RuntimeError(f"Failed to capture snapshot for case={case_id}, seed={seed}, week={snapshot_week}")
    # Only observed KPIs up to snapshot_week; never cause IDs or later weeks.
    kpis = result["weekly_kpis"]
    summary = {
        "profit_week": round(float(kpis[snapshot_week]["profit"]), 2),
        "cash_collected": round(float(kpis[snapshot_week]["cash_balance"]), 2),
    }
    if snapshot_week > 0:
        summary["profit_prev"] = round(float(kpis[snapshot_week - 1]["profit"]), 2)
    return {**captured["state"], "summary": summary}


def _detect_fallback_reason(result: dict[str, Any], mode: str, *, auto_escalate: bool = False) -> str | None:
    if mode == "d0" or result.get("blocked"):
        return None
    trace = result.get("agent_trace") or []
    triage_steps = [s for s in trace if s.get("role") == "triage"]
    if auto_escalate and triage_steps and triage_steps[0].get("escalation_level") == "L0":
        return None
    for step in trace:
        if step.get("output_injection_flags"):
            return "output_injection"
        if step.get("critic_invalid_response"):
            return "critic_invalid_response"
        if step.get("critic_rejected"):
            return "critic_rejected"
    llm_steps = [s for s in trace if s.get("step") == "llm" and s.get("role") in ("diagnostician", "analyst")]
    if not llm_steps:
        return None
    if all("causes_ranked" not in str(s.get("content_summary", "")) for s in llm_steps):
        return "parse_empty"
    return None


def _run_one(
    mode: str,
    case_id: str,
    truth_ids: list[str],
    seed: int,
    snapshot_week: int,
    state: dict[str, Any],
    question: str,
    *,
    execution_mode: str = "mock",
    auto_escalate: bool = False,
    kb_enabled: bool | None = None,
    budget: EvalBudgetTracker | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    from agents import ask_team
    from agents.tools.or_tools import metrics_summary_with_notes
    from gateway.client import reset_gateway
    import kb

    metrics, unavailable_reasons = metrics_summary_with_notes(state)
    snap_hash = _snapshot_hash(state)
    effective_auto = auto_escalate or mode == "auto"
    requested_mode = "d0" if mode == "auto" else mode
    kb_flag = kb.is_kb_enabled() if kb_enabled is None else kb_enabled
    tenant_prefix = f"eval_{execution_mode}"
    tenant_id = f"{tenant_prefix}_{mode}_{case_id}_{seed}"
    record: dict[str, Any] = {
        "mode": mode,
        "effective_mode": None,
        "execution_mode": execution_mode.upper(),
        "auto_escalate": effective_auto,
        "case_id": case_id,
        "is_control": case_id == CONTROL_CASE_ID,
        "truth_ids": truth_ids,
        "seed": seed,
        "snapshot_week": snapshot_week,
        "snapshot_hash": snap_hash,
        "metrics_from_history": metrics,
        "metrics_unavailable_reasons": unavailable_reasons,
        "raw_predicted_ids": [],
        "approved_root_cause_ids": [],
        "symptom_signal_ids": [],
        "unapproved_prediction_ids": [],
        "mapped_proxy_ids": [],
        "blocked": False,
        "security_rejected": False,
        "fallback_reason": None,
        "escalation_level": None,
        "triage_reasons": [],
        "matched_source": None,
        "agents_planned": [],
        "rejected_cause_ids": [],
        "is_unknown_prediction": False,
        "kb_enabled": kb_flag,
        "kb_hits": 0,
        "kb_chars": 0,
        "kb_injection_flags_count": 0,
        "halting_stopped_early": False,
        "halting_max_confidence": None,
        "llm_steps_executed": 0,
        "critic_executed": False,
        "critic_rejected": False,
        "critic_invalid_response": False,
        "number_flag_count": None,
        "replay_ids": [],
        "mock_tokens_estimated": None,
        "tokens_actual": None,
        "cost_usd_actual": None,
        "latency_ms": None,
        "error": None,
    }
    failure: dict[str, Any] | None = None

    env_overrides = _env_for_execution_mode(execution_mode, kb_enabled, budget=budget)
    with _temp_env(env_overrides):
        reset_gateway()
        t0 = time.perf_counter()
        try:
            res = ask_team(
                question,
                state,
                mode=requested_mode,
                tenant_id=tenant_id,
                auto_escalate=effective_auto,
            )
        except Exception as exc:  # noqa: BLE001 — record failures without dropping from denominator
            record["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)
            record["error"] = f"{type(exc).__name__}: {exc}"
            failure = {
                "mode": mode,
                "execution_mode": execution_mode.upper(),
                "case_id": case_id,
                "seed": seed,
                "error_type": type(exc).__name__,
                "error_message": str(exc),
                "latency_ms": record["latency_ms"],
            }
            return record, failure
        record["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)

    record["effective_mode"] = res.get("mode", requested_mode)
    raw_ids = [str(c["cause_id"]) for c in (res.get("causes_ranked") or []) if isinstance(c, dict) and c.get("cause_id")]
    classified = _classify_prediction_ids(raw_ids)
    record["raw_predicted_ids"] = raw_ids
    record["approved_root_cause_ids"] = classified["approved_root_cause_ids"]
    record["symptom_signal_ids"] = classified["symptom_signal_ids"]
    record["unapproved_prediction_ids"] = classified["unapproved_prediction_ids"]
    record["is_unknown_prediction"] = bool(raw_ids) and all(cid == "unknown" for cid in raw_ids)
    record["mapped_proxy_ids"] = map_d0_proxy_ids(raw_ids) if record["effective_mode"] == "d0" and not effective_auto else []
    record["blocked"] = bool(res.get("blocked"))
    record["fallback_reason"] = _detect_fallback_reason(res, str(record["effective_mode"]), auto_escalate=effective_auto)

    trace = res.get("agent_trace") or []
    triage_steps = [s for s in trace if s.get("role") == "triage"]
    if triage_steps:
        t0 = triage_steps[0]
        record["escalation_level"] = t0.get("escalation_level")
        record["triage_reasons"] = list(t0.get("triage_reasons") or [])
        record["matched_source"] = t0.get("matched_source")
        record["agents_planned"] = list(t0.get("agents_planned") or [])

    rejected_ids: list[str] = []
    for s in trace:
        for cid in (s.get("rejected_cause_ids") or []):
            if cid not in rejected_ids:
                rejected_ids.append(str(cid))
    record["rejected_cause_ids"] = rejected_ids
    record["security_rejected"] = any(bool(s.get("security_rejected")) for s in trace)

    llm_steps = [s for s in trace if s.get("step") == "llm"]
    record["llm_steps_executed"] = len(llm_steps)
    record["kb_hits"] = sum(int(s.get("kb_hits") or 0) for s in llm_steps)
    record["kb_chars"] = sum(int(s.get("kb_chars") or 0) for s in llm_steps)
    record["kb_injection_flags_count"] = sum(len(s.get("kb_injection_flags") or []) for s in llm_steps)
    record["halting_stopped_early"] = any(bool(s.get("halting_stopped_early")) for s in llm_steps)
    confs = [
        float(s["halting_confidence"])
        for s in llm_steps
        if isinstance(s.get("halting_confidence"), (int, float)) and not isinstance(s.get("halting_confidence"), bool)
    ]
    if confs:
        record["halting_max_confidence"] = round(max(confs), 4)

    replay_ids = [str(s["replay_id"]) for s in llm_steps if s.get("replay_id")]
    if not replay_ids and res.get("replay_id"):
        replay_ids = [str(res["replay_id"])]
    record["replay_ids"] = replay_ids

    critic_steps = [s for s in trace if s.get("role") == "critic"]
    if critic_steps:
        record["critic_executed"] = True
        record["critic_rejected"] = any(bool(s.get("critic_rejected")) for s in critic_steps)
        record["critic_invalid_response"] = any(bool(s.get("critic_invalid_response")) for s in critic_steps)

    if llm_steps or record["effective_mode"] in ("s", "s_plus"):
        record["number_flag_count"] = sum(len(s.get("number_flags") or []) for s in llm_steps)
        if execution_mode == "mock":
            record["mock_tokens_estimated"] = res.get("tokens")
        else:
            record["tokens_actual"] = res.get("tokens")
            record["cost_usd_actual"] = float(res.get("cost_usd") or 0.0)

    return record, None


def _summarize_accuracy(rows: list[dict[str, Any]], use_proxy: bool) -> dict[str, Any]:
    labeled = [r for r in rows if not r["is_control"] and r["error"] is None and not r["blocked"]]
    if not labeled:
        return {"hit_at_1": None, "hit_at_3": None, "precision": None, "recall": None, "f1": None, "mrr": None}
    per_run = [
        _ranking_metrics(r["mapped_proxy_ids"] if use_proxy else r["raw_predicted_ids"], r["truth_ids"])
        for r in labeled
    ]
    return {
        key: _avg([float(m[key]) for m in per_run if m[key] is not None])
        for key in ("hit_at_1", "hit_at_3", "precision", "recall", "f1", "mrr")
    }


def _summarize_escalation(non_blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    triaged = [r for r in non_blocked if r.get("escalation_level") is not None]
    if not triaged:
        return None
    counts = {"L0": 0, "L1": 0, "L2": 0, "L3": 0}
    for r in triaged:
        lvl = str(r["escalation_level"])
        counts[lvl] = counts.get(lvl, 0) + 1
    total = len(triaged)
    return {
        "counts": counts,
        "rates": {lvl: round(cnt / total, 4) for lvl, cnt in counts.items()},
    }


def _summarize_taxonomy(
    non_blocked: list[dict[str, Any]],
    *,
    symptom_signals_only: bool = False,
) -> dict[str, Any]:
    total = len(non_blocked)
    if not total:
        return {
            "unknown_rate": None,
            "taxonomy_rejected_runs_rate": None,
            "rejected_cause_ids_count": 0,
            "symptom_signal_runs_rate": None,
            "approved_root_cause_runs_rate": None,
            "unapproved_prediction_runs_rate": None,
            "symptom_labels_excluded_from_root_causes_count": 0,
            "taxonomy_compliance_rate": None,
            "taxonomy_compliance_status": (
                "NOT_APPLICABLE_SYMPTOM_SIGNALS_ONLY" if symptom_signals_only else "NO_RUNS"
            ),
        }
    unknown_runs = sum(1 for r in non_blocked if r.get("is_unknown_prediction"))
    rejected_runs = sum(1 for r in non_blocked if r.get("rejected_cause_ids"))
    rejected_total = sum(len(r.get("rejected_cause_ids") or []) for r in non_blocked)
    symptom_runs = sum(1 for r in non_blocked if r.get("symptom_signal_ids"))
    approved_runs = sum(1 for r in non_blocked if r.get("approved_root_cause_ids"))
    unapproved_runs = sum(1 for r in non_blocked if r.get("unapproved_prediction_ids"))
    symptom_label_count = sum(len(r.get("symptom_signal_ids") or []) for r in non_blocked)
    non_compliant_runs = sum(
        1
        for r in non_blocked
        if r.get("rejected_cause_ids")
        or r.get("symptom_signal_ids")
        or r.get("unapproved_prediction_ids")
    )
    if symptom_signals_only:
        compliance_rate: float | None = None
        compliance_status = "NOT_APPLICABLE_SYMPTOM_SIGNALS_ONLY"
    else:
        compliance_rate = round((total - non_compliant_runs) / total, 4)
        compliance_status = "APPLICABLE_ROOT_CAUSE_MODE"
    return {
        "unknown_rate": round(unknown_runs / total, 4),
        "taxonomy_rejected_runs_rate": round(rejected_runs / total, 4),
        "rejected_cause_ids_count": rejected_total,
        "symptom_signal_runs_rate": round(symptom_runs / total, 4),
        "approved_root_cause_runs_rate": round(approved_runs / total, 4),
        "unapproved_prediction_runs_rate": round(unapproved_runs / total, 4),
        "symptom_labels_excluded_from_root_causes_count": symptom_label_count,
        "taxonomy_compliance_rate": compliance_rate,
        "taxonomy_compliance_status": compliance_status,
    }


def _summarize_kb(non_blocked: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(non_blocked)
    kb_enabled_any = any(bool(r.get("kb_enabled")) for r in non_blocked)
    hit_runs = sum(1 for r in non_blocked if (r.get("kb_hits") or 0) > 0)
    return {
        "kb_enabled": kb_enabled_any,
        "kb_hit_runs": hit_runs,
        "kb_hit_rate": round(hit_runs / total, 4) if total else None,
        "kb_hits_total": sum(int(r.get("kb_hits") or 0) for r in non_blocked),
        "kb_chars_total": sum(int(r.get("kb_chars") or 0) for r in non_blocked),
        "kb_injection_flags_total": sum(int(r.get("kb_injection_flags_count") or 0) for r in non_blocked),
    }


def _summarize_halting(non_blocked: list[dict[str, Any]]) -> dict[str, Any]:
    llm_runs = [r for r in non_blocked if (r.get("llm_steps_executed") or 0) > 0]
    confs = [float(r["halting_max_confidence"]) for r in llm_runs if r.get("halting_max_confidence") is not None]
    return {
        "halting_early_stop_rate": (
            round(sum(1 for r in llm_runs if r.get("halting_stopped_early")) / len(llm_runs), 4)
            if llm_runs
            else None
        ),
        "avg_halting_confidence": _avg(confs),
        "avg_llm_steps": _avg([float(r["llm_steps_executed"]) for r in non_blocked]),
    }


def _summarize_mode(
    mode: str,
    rows: list[dict[str, Any]],
    *,
    execution_mode: str = "mock",
) -> dict[str, Any]:
    total = len(rows)
    errors = [r for r in rows if r["error"] is not None]
    blocked = [r for r in rows if r["blocked"]]
    non_blocked = [r for r in rows if r["error"] is None and not r["blocked"]]
    controls = [r for r in non_blocked if r["is_control"]]
    llm_runs = [r for r in non_blocked if (r.get("llm_steps_executed") or 0) > 0]
    missing_replay = sum(1 for r in llm_runs if not r.get("replay_ids"))

    latencies = [
        float(r["latency_ms"])
        for r in rows
        if isinstance(r.get("latency_ms"), (int, float)) and not isinstance(r.get("latency_ms"), bool)
    ]

    summary: dict[str, Any] = {
        "runs_total": total,
        "exception_rate": round(len(errors) / total, 4) if total else None,
        "guard_block_rate": round(len(blocked) / total, 4) if total else None,
        "security_rejected_rate": (
            round(sum(1 for r in non_blocked if r.get("security_rejected")) / len(non_blocked), 4)
            if non_blocked
            else None
        ),
        "escalation_summary": _summarize_escalation(non_blocked),
        "taxonomy_summary": _summarize_taxonomy(non_blocked, symptom_signals_only=(mode == "d0")),
        "kb_summary": _summarize_kb(non_blocked),
        "halting_summary": _summarize_halting(non_blocked),
        "avg_latency_ms": _avg(latencies),
        "missing_replay_id_rate": round(missing_replay / len(llm_runs), 4) if llm_runs else None,
        "real_tokens": None,
        "real_cost_usd": None,
    }

    if mode == "d0":
        ctrl_fp = [r for r in controls if any(cid != "unknown" for cid in r["raw_predicted_ids"])]
        ctrl_symptom_fp = [r for r in controls if r.get("symptom_signal_ids")]
        summary.update(
            {
                "accuracy_status": "EVALUABLE_D0_RULES",
                "prediction_kind": "symptom_signals_only",
                "strict_exact_id": _summarize_accuracy(rows, use_proxy=False),
                "documented_proxy_map": _summarize_accuracy(rows, use_proxy=True),
                "control_false_positive_rate": round(len(ctrl_fp) / len(controls), 4) if controls else None,
                "control_symptom_alarm_rate": round(len(ctrl_symptom_fp) / len(controls), 4) if controls else None,
                "d0_fallback_rate": None,
                "critic_reject_rate": None,
                "critic_parse_fail_rate": None,
                "number_flag_rate": None,
            }
        )
        return summary

    fallbacks = [r for r in non_blocked if r["fallback_reason"] is not None]
    fb_breakdown: dict[str, int] = {}
    for r in fallbacks:
        reason = str(r["fallback_reason"])
        fb_breakdown[reason] = fb_breakdown.get(reason, 0) + 1

    critic_runs = [r for r in non_blocked if r["critic_executed"]]
    flagged_runs = [r for r in non_blocked if (r["number_flag_count"] or 0) > 0]
    critic_applicable = mode in ("s_plus", "auto") and bool(critic_runs)

    if execution_mode == "mock":
        mock_in = sum((r["mock_tokens_estimated"] or {}).get("in", 0) for r in non_blocked)
        mock_out = sum((r["mock_tokens_estimated"] or {}).get("out", 0) for r in non_blocked)
        mock_cached = sum((r["mock_tokens_estimated"] or {}).get("cached", 0) for r in non_blocked)
        accuracy_status = "NOT_EVALUABLE_IN_MOCK"
        strict_metrics = None
        proxy_metrics = None
        ctrl_fp_rate = None
        mock_diag: dict[str, Any] | None = {
            "token_source": "MOCK_ESTIMATE",
            "mock_tokens_in_total": mock_in,
            "mock_tokens_out_total": mock_out,
            "mock_tokens_cached_total": mock_cached,
        }
    else:
        actual_in = sum((r["tokens_actual"] or {}).get("in", 0) for r in non_blocked)
        actual_out = sum((r["tokens_actual"] or {}).get("out", 0) for r in non_blocked)
        actual_cached = sum((r["tokens_actual"] or {}).get("cached", 0) for r in non_blocked)
        actual_cost = round(sum(float(r["cost_usd_actual"] or 0.0) for r in non_blocked), 8)
        ctrl_fp = [r for r in controls if any(cid != "unknown" for cid in r["raw_predicted_ids"])]
        accuracy_status = f"EVALUABLE_{execution_mode.upper()}"
        strict_metrics = _summarize_accuracy(rows, use_proxy=False)
        proxy_metrics = None
        ctrl_fp_rate = round(len(ctrl_fp) / len(controls), 4) if controls else None
        summary["real_tokens"] = {
            "token_source": "PROVIDER" if execution_mode == "real" else "PROVIDER_OR_REPLAY",
            "in": actual_in,
            "out": actual_out,
            "cached": actual_cached,
        }
        summary["real_cost_usd"] = actual_cost
        mock_diag = None

    summary.update(
        {
            "accuracy_status": accuracy_status,
            "strict_exact_id": strict_metrics,
            "documented_proxy_map": proxy_metrics,
            "control_false_positive_rate": ctrl_fp_rate,
            "d0_fallback_rate": round(len(fallbacks) / len(non_blocked), 4) if non_blocked else None,
            "d0_fallback_breakdown": fb_breakdown,
            "critic_reject_rate": (
                round(sum(1 for r in critic_runs if r["critic_rejected"]) / len(critic_runs), 4)
                if critic_applicable
                else None
            ),
            "critic_parse_fail_rate": (
                round(sum(1 for r in critic_runs if r["critic_invalid_response"]) / len(critic_runs), 4)
                if critic_applicable
                else None
            ),
            "number_flag_rate": round(len(flagged_runs) / len(non_blocked), 4) if non_blocked else None,
            "mock_diagnostics": mock_diag,
        }
    )
    return summary


def validate_output_path(out_path: Path, *, allow_repo_output: bool = False) -> Path:
    resolved = out_path.resolve()
    if not allow_repo_output:
        try:
            resolved.relative_to(ROOT)
        except ValueError:
            return resolved
        raise ValueError(f"Refusing to write evaluation output inside repository: {resolved}")
    return resolved


def run_evaluation(
    *,
    execution_mode: str = "mock",
    seeds: list[int] | tuple[int, ...] = DEFAULT_SEEDS,
    modes: list[str] | tuple[str, ...] = DEFAULT_MODES,
    question: str = DEFAULT_QUESTION_AR,
    known_causes_path: Path = KNOWN_CAUSES_PATH,
    auto_escalate: bool = False,
    kb_enabled: bool | None = None,
    max_cost_usd: float | None = None,
    max_tokens: int | None = None,
    reserve_cost_usd: float | None = None,
    reserve_tokens: int | None = None,
) -> dict[str, Any]:
    """Run reproducible evaluation across known dev causes + no-cause control."""
    if execution_mode not in EXECUTION_MODES:
        raise ValueError(f"Unsupported execution_mode={execution_mode!r}; expected one of {EXECUTION_MODES}")

    budget = EvalBudgetTracker(
        max_cost_usd=_validate_optional_non_negative_float("max_cost_usd", max_cost_usd),
        max_tokens=_validate_optional_non_negative_int("max_tokens", max_tokens),
        reserve_cost_usd=_validate_optional_non_negative_float("reserve_cost_usd", reserve_cost_usd),
        reserve_tokens=_validate_optional_non_negative_int("reserve_tokens", reserve_tokens),
    )

    eval_t0 = time.perf_counter()
    real_cfg: dict[str, Any] | None = None
    env_overrides = _env_for_execution_mode(execution_mode, kb_enabled, budget=budget)
    with _temp_env(env_overrides):
        if execution_mode == "real":
            real_cfg = _verify_real_gateway_config()

        known = load_known_causes(known_causes_path)
        cases: list[tuple[str, list[str]]] = [(str(c["id"]), [str(c["id"])]) for c in known]
        cases.append((CONTROL_CASE_ID, []))

        all_rows: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []

        for case_id, truth_ids in cases:
            if case_id not in LOCKED_SNAPSHOT_WEEKS:
                raise ValueError(f"Missing pre-committed snapshot week for case_id={case_id}")
            snap_week = LOCKED_SNAPSHOT_WEEKS[case_id]
            for seed in seeds:
                if budget.stopped_early and any((auto_escalate or m != "d0") for m in modes):
                    budget.skipped_runs += len(modes)
                    continue
                state = build_case_snapshot(case_id, seed, snap_week)
                for mode in modes:
                    uses_llm = auto_escalate or mode != "d0"
                    if not budget.can_schedule(uses_llm=uses_llm):
                        budget.skipped_runs += 1
                        continue
                    row, err = _run_one(
                        mode,
                        case_id,
                        truth_ids,
                        seed,
                        snap_week,
                        state,
                        question,
                        execution_mode=execution_mode,
                        auto_escalate=auto_escalate,
                        kb_enabled=kb_enabled,
                        budget=budget,
                    )
                    all_rows.append(row)
                    if err is not None:
                        failures.append(err)
                        if "gateway halting:" in str(err.get("error_message", "")).lower():
                            budget.stopped_early = True
                            budget.stop_reason = f"gateway halting triggered: {err['error_message']}"
                    run_cost = float(row.get("cost_usd_actual") or 0.0)
                    tok_obj = (
                        row.get("mock_tokens_estimated")
                        if execution_mode == "mock"
                        else row.get("tokens_actual")
                    ) or {}
                    run_tok = int(tok_obj.get("in", 0) or 0) + int(tok_obj.get("out", 0) or 0)
                    budget.record(cost_usd=run_cost, tokens=run_tok)

    total_duration_s = round(time.perf_counter() - eval_t0, 4)
    all_latencies = [
        float(r["latency_ms"])
        for r in all_rows
        if isinstance(r.get("latency_ms"), (int, float)) and not isinstance(r.get("latency_ms"), bool)
    ]

    metrics_by_mode = {
        mode: _summarize_mode(
            mode,
            [r for r in all_rows if r["mode"] == mode],
            execution_mode=execution_mode,
        )
        for mode in modes
    }

    is_mock = execution_mode == "mock"
    provider_label = (
        "fake/text-gen"
        if is_mock
        else (",".join(real_cfg["models"]) if real_cfg else "replay-fixtures")
    )
    real_tokens_total: dict[str, Any] | None = None
    real_cost_total: float | None = None
    if not is_mock:
        non_err_modes = [m for m in metrics_by_mode.values() if isinstance(m.get("real_tokens"), dict)]
        real_tokens_total = {
            "in": sum(int(m["real_tokens"]["in"]) for m in non_err_modes),
            "out": sum(int(m["real_tokens"]["out"]) for m in non_err_modes),
            "cached": sum(int(m["real_tokens"]["cached"]) for m in non_err_modes),
        }
        real_cost_total = round(sum(float(m.get("real_cost_usd") or 0.0) for m in metrics_by_mode.values()), 8)

    return {
        "execution_mode": execution_mode.upper(),
        "is_mock": is_mock,
        "provider": provider_label,
        "dataset": "known_dev",
        "auto_escalate": auto_escalate,
        "kb_enabled_override": kb_enabled,
        "known_causes_count": len(known),
        "includes_no_cause_control": True,
        "locked_snapshot_weeks": dict(LOCKED_SNAPSHOT_WEEKS),
        "d0_diagnosis_labels": list(D0_DIAGNOSIS_LABELS),
        "taxonomy_warning": dict(TAXONOMY_WARNING),
        "d0_proxy_cause_map": dict(D0_PROXY_CAUSE_MAP),
        "seeds": list(seeds),
        "modes": list(modes),
        "question": question,
        "real_tokens": real_tokens_total,
        "real_cost_usd": real_cost_total,
        "avg_latency_ms": _avg(all_latencies),
        "total_duration_s": total_duration_s,
        "budget_summary": budget.to_summary(),
        "mock_limitations": list(MOCK_LIMITATIONS) if is_mock else [],
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "metrics_by_mode": metrics_by_mode,
        "failures_and_exceptions": failures,
        "per_case_runs": all_rows,
    }


def run_mock_evaluation(
    *,
    seeds: list[int] | tuple[int, ...] = DEFAULT_SEEDS,
    modes: list[str] | tuple[str, ...] = DEFAULT_MODES,
    question: str = DEFAULT_QUESTION_AR,
    known_causes_path: Path = KNOWN_CAUSES_PATH,
    auto_escalate: bool = False,
    kb_enabled: bool | None = None,
    max_cost_usd: float | None = None,
    max_tokens: int | None = None,
    reserve_cost_usd: float | None = None,
    reserve_tokens: int | None = None,
) -> dict[str, Any]:
    """Backwards-compatible wrapper for offline MOCK evaluation."""
    return run_evaluation(
        execution_mode="mock",
        seeds=seeds,
        modes=modes,
        question=question,
        known_causes_path=known_causes_path,
        auto_escalate=auto_escalate,
        kb_enabled=kb_enabled,
        max_cost_usd=max_cost_usd,
        max_tokens=max_tokens,
        reserve_cost_usd=reserve_cost_usd,
        reserve_tokens=reserve_tokens,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diagnosis evaluation on known dev causes only.")
    parser.add_argument("--execution-mode", choices=EXECUTION_MODES, default="mock", help="Evaluation execution mode.")
    parser.add_argument("--seeds", default="42,43,44", help="Comma-separated CRN seeds.")
    parser.add_argument("--modes", default="d0,s,s_plus", help="Comma-separated modes (d0, s, s_plus, auto).")
    parser.add_argument("--auto-escalate", action="store_true", help="Enable L0-L3 triage routing.")
    parser.add_argument("--kb", choices=("inherit", "on", "off"), default="inherit", help="Control COD_KB_ENABLED.")
    parser.add_argument("--max-cost-usd", type=float, default=None, help="Cumulative global cost cap across all runs.")
    parser.add_argument("--max-tokens", type=int, default=None, help="Cumulative global token cap across all runs.")
    parser.add_argument("--reserve-cost-usd", type=float, default=None, help="Optional per-run preflight cost reservation.")
    parser.add_argument("--reserve-tokens", type=int, default=None, help="Optional per-run preflight token reservation.")
    parser.add_argument("--out", default=str(DEFAULT_OUT_PATH), help="Output JSON path (must be outside repo).")
    parser.add_argument("--question", default=DEFAULT_QUESTION_AR, help="Diagnosis prompt used across all modes.")
    args = parser.parse_args(argv)

    os.environ.setdefault("GATEWAY_LEDGER_DIR", "/tmp/cod_eval_ledger")
    os.environ.setdefault("GATEWAY_REPLAY_DIR", "/tmp/cod_eval_vcr")

    out_path = validate_output_path(Path(args.out))
    seeds = [int(s.strip()) for s in args.seeds.split(",") if s.strip()]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    kb_override = None if args.kb == "inherit" else (args.kb == "on")

    report = run_evaluation(
        execution_mode=args.execution_mode,
        seeds=seeds,
        modes=modes,
        question=args.question,
        auto_escalate=args.auto_escalate,
        kb_enabled=kb_override,
        max_cost_usd=args.max_cost_usd,
        max_tokens=args.max_tokens,
        reserve_cost_usd=args.reserve_cost_usd,
        reserve_tokens=args.reserve_tokens,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "out": str(out_path),
                "execution_mode": report["execution_mode"],
                "total_duration_s": report["total_duration_s"],
                "avg_latency_ms": report["avg_latency_ms"],
                "budget_summary": report["budget_summary"],
                "d0_contract": build_report()["evaluation"],
                "metrics_by_mode": report["metrics_by_mode"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_report(known_causes_path: Path = KNOWN_CAUSES_PATH) -> dict[str, Any]:
    """Build the supervisor-approved D0 symptom-contract evaluation report.

    Never opens sealed cause data and never conflates D0 symptom labels with
    simulator root-cause IDs.
    """
    from agents.d0 import D0_LABEL_LEVEL, diagnose

    known = load_known_causes(known_causes_path)
    return {
        "known_root_cause_ids": [cause["id"] for cause in known],
        "d0_diagnosis_level": D0_LABEL_LEVEL,
        "d0_symptom_ids": list(D0_DIAGNOSIS_LABELS),
        "evaluation": {
            "root_cause_accuracy": {
                "status": "NOT_EVALUABLE",
                "value": None,
                "reason": (
                    "D0 predicts observable symptoms, while simulator ground truth "
                    "contains root causes. No independently validated symptom labels "
                    "are currently available for a like-for-like score."
                ),
            },
            "symptom_accuracy": {
                "status": "NOT_EVALUABLE",
                "value": None,
                "reason": "Independent symptom-level ground-truth annotations are not available.",
            },
        },
        "sealed_data_access": "NOT_ACCESSED",
        "empty_state_smoke": diagnose("diagnosis evaluation smoke test", {}),
    }


if __name__ == "__main__":
    raise SystemExit(main())
