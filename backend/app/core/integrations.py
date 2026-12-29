from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass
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
        imported = importlib.import_module(module)
        version = getattr(imported, "__version__", None)
        return True, str(version) if version else "imported"
    except Exception as exc:  # noqa: BLE001
        logger.debug("integration %s unavailable: %s", module, exc)
        return False, None


def plan_week(
    state: dict[str, Any],
    constraints: dict[str, Any] | None = None,
    engine: str | None = None,
) -> dict[str, Any]:
    engine_key = engine or settings.ENGINE or "a2"
    try:
        from core.engine import plan_week as real_plan_week
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("محرك التخطيط الحقيقي core.engine غير متاح؛ أُوقفت الخطة.") from exc
    return real_plan_week(state, constraints=constraints, engine=engine_key)


def demo_store(seed: int = 42, weeks: int = 12) -> dict[str, Any]:
    ok, _ = _try_import("sim")
    if ok:
        from sim import demo_store as simulator_demo
        return simulator_demo(seed=seed, weeks=weeks)
    from backend.app.fixtures.demo_state import bundled_demo_state
    return bundled_demo_state(weeks=weeks)


def ask_team(
    question: str,
    state: dict[str, Any],
    mode: str | None = None,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    team = mode or settings.TEAM or "d0"
    try:
        from agents import ask_team as real_ask_team
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("خدمة الوكلاء غير متاحة؛ لا توجد إجابة تجريبية بديلة.") from exc
    return real_ask_team(question, state, mode=team, tenant_id=tenant_id or "")


def creative(
    brief: str,
    state: dict[str, Any],
    tenant_id: str | None = None,
    selected_discounts: list[dict[str, Any]] | None = None,
    customer_constraints: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    try:
        from agents import creative as real_creative
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("مسار الإبداع غير متاح حاليًا.") from exc
    return real_creative(
        brief,
        state,
        tenant_id=tenant_id,
        selected_discounts=selected_discounts or [],
        customer_constraints=customer_constraints or [],
    )


def translate_constraints(
    message: str,
    state: dict[str, Any],
    tenant_id: str | None = None,
) -> dict[str, Any]:
    try:
        from agents import translate_constraints as real_translate_constraints
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("خدمة تحويل الرسائل إلى قيود غير متاحة.") from exc
    return real_translate_constraints(message, state, tenant_id=tenant_id)


def guard_check(text: str) -> dict[str, Any]:
    try:
        from agents.guard import check
        return check(text)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("خدمة فحص رسائل العميل غير متاحة؛ تم إيقاف الطلب.") from exc


def scrub_record(record: dict[str, Any]) -> dict[str, Any]:
    try:
        from privacy import scrub_record as privacy_scrub
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("خدمة إزالة البيانات الشخصية غير متاحة؛ لن يتم حفظ السجل.") from exc
    return privacy_scrub(record)


def scrub_text(text: str) -> str:
    try:
        from privacy import scrub_text as privacy_scrub_text
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("خدمة إزالة البيانات الشخصية غير متاحة.") from exc
    return privacy_scrub_text(text)


def system_components() -> list[ComponentInfo]:
    components = [
        ("core.engine", settings.ENGINE or "a2"),
        ("sim", None),
        ("agents", settings.TEAM or "d0"),
        ("privacy", None),
        ("gateway", None),
    ]
    output: list[ComponentInfo] = []
    for name, flag in components:
        ok, version = _try_import(name)
        output.append(ComponentInfo(
            name=name,
            status="real" if ok else "stub",
            version=version,
            flag_value=flag,
        ))
    return output
