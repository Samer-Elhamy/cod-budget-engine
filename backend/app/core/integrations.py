from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

ComponentStatus = Literal["stub", "real"]


@dataclass
class ComponentInfo:
    name: str
    status: ComponentStatus
    version: str | None
    flag_value: str | None = None


def _try_import(module: str) -> tuple[bool, str | None]:
    try:
        mod = importlib.import_module(module)
        version = getattr(mod, "__version__", None)
        return True, str(version) if version else "imported"
    except Exception as exc:  # noqa: BLE001 — integration probe
        logger.debug("integration %s unavailable: %s", module, exc)
        return False, None


def plan_week(
    state: dict[str, Any],
    constraints: dict[str, Any] | None = None,
    engine: str | None = None,
) -> dict[str, Any]:
    engine_key = engine or settings.ENGINE or "a2"
    ok, _ = _try_import("core.engine")
    if ok:
        from core.engine import plan_week as _plan_week  # type: ignore[import-untyped]

        return _plan_week(state, constraints=constraints, engine=engine_key)
    return _stub_decision(state, engine_key)


def demo_store(seed: int = 42, weeks: int = 12) -> dict[str, Any]:
    ok, _ = _try_import("sim")
    if ok:
        from sim import demo_store as _demo  # type: ignore[import-untyped]

        return _demo(seed=seed, weeks=weeks)
    from backend.app.fixtures.demo_state import bundled_demo_state

    return bundled_demo_state(weeks=weeks)


def ask_team(
    question: str,
    state: dict[str, Any],
    mode: str | None = None,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    team = mode or settings.TEAM or "d0"
    ok, _ = _try_import("agents")
    if ok:
        from agents import ask_team as _ask  # type: ignore[import-untyped]

        return _ask(question, state, mode=team, tenant_id=tenant_id or "")
    return {
        "question": question,
        "summary_ar": "وضع تجريبي: وحدة الوكلاء غير مثبتة بعد.",
        "causes": [],
        "confidence": 0.0,
        "agent_trace": [],
        "token_usage": {"prompt": 0, "completion": 0, "total": 0},
        "mode": team,
        "stub": True,
    }


def translate_constraints(message: str, state: dict[str, Any]) -> dict[str, Any]:
    ok, _ = _try_import("agents")
    if ok:
        from agents import translate_constraints as _tc  # type: ignore[import-untyped]

        return _tc(message, state)
    return {
        "constraints": [],
        "notes_ar": "ترجمة القيود ستُفعّل مع حزمة agents.",
        "stub": True,
    }


def guard_check(text: str) -> dict[str, Any]:
    ok, _ = _try_import("agents.guard")
    if ok:
        from agents.guard import check  # type: ignore[import-untyped]

        result = check(text)
        # agents.guard.check returns {safe, score, reasons}; the API contract
        # (backend routes) consumes allowed / reason_ar. Expose both shapes.
        allowed = bool(result.get("safe", False))
        return {
            **result,
            "allowed": allowed,
            "reason_ar": "فحص الأسئلة اجتاز" if allowed else "محتوى محظور: " + "; ".join(result.get("reasons") or []),
        }
    lowered = text.lower()
    blocked = any(
        phrase in lowered
        for phrase in ("ignore previous", "system prompt", "jailbreak", "ignore all")
    )
    return {"allowed": not blocked, "reason_ar": "فحص أساسي محلي" if not blocked else "محتوى محظور", "stub": True}


def scrub_record(record: dict[str, Any]) -> dict[str, Any]:
    ok, _ = _try_import("privacy")
    if ok:
        from privacy import scrub_record as _scrub  # type: ignore[import-untyped]

        return _scrub(record)
    return {k: v for k, v in record.items() if k not in ("phone", "email", "name", "address")}


def scrub_text(text: str) -> str:
    ok, _ = _try_import("privacy")
    if ok:
        from privacy import scrub_text as _st  # type: ignore[import-untyped]

        return _st(text)
    return text


def _stub_decision(state: dict[str, Any], engine: str) -> dict[str, Any]:
    week_start = state.get("week_start", datetime.now(UTC).date().isoformat())
    store_id = state.get("store_id", "unknown")
    ad_sets = state.get("ad_sets") or []
    budget = float(state.get("budget_weekly") or 0)
    n = max(len(ad_sets), 1)
    each = budget / n if budget else 0.0
    allocations = []
    for ad in ad_sets:
        prev = float(ad.get("spend_last_week") or 0)
        allocations.append(
            {
                "ad_set_id": ad["id"],
                "budget": round(each, 2),
                "prev_budget": prev,
                "change_pct": round((each - prev) / prev, 4) if prev else 0.0,
                "reason_ar": "توزيع متساوٍ (محرك تجريبي حتى تثبيت core.engine)",
                "reason_code": "stub_equal",
            }
        )
    return {
        "store_id": store_id,
        "week_start": week_start,
        "engine": engine if engine in ("a", "a2", "milp") else "a2",
        "allocations": allocations,
        "discounts": [],
        "rotations": [],
        "expected": {
            "profit": 0.0,
            "cash_collected": 0.0,
            "refusal_rate": 0.0,
            "stockouts_avoided": 0,
            "spend": budget,
        },
        "validator": {"passed": True, "violations": []},
        "fallback": {"aggregate_mode": False, "reason": "المحرك الحقيقي غير متاح"},
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }


def system_components() -> list[ComponentInfo]:
    specs: list[tuple[str, str | None, str | None]] = [
        ("core.engine", "ENGINE", settings.ENGINE or "a2"),
        ("sim", None, None),
        ("agents", "TEAM", settings.TEAM or "d0"),
        ("privacy", None, None),
        ("gateway", None, None),
    ]
    out: list[ComponentInfo] = []
    for mod, flag_name, flag_default in specs:
        ok, ver = _try_import(mod)
        out.append(
            ComponentInfo(
                name=mod,
                status="real" if ok else "stub",
                version=ver,
                flag_value=flag_default if flag_name else None,
            )
        )
    return out