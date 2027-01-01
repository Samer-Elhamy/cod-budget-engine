"""Hard constraint checks on decisions."""

from __future__ import annotations

import math
from typing import Any


def default_constraints(state: dict[str, Any], constraints: dict[str, Any] | None) -> dict[str, Any]:
    c = dict(constraints or {})
    c.setdefault("max_change_pct", 0.25)
    return c


def validate_decision(
    state: dict[str, Any],
    decision: dict[str, Any],
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return ``{passed, violations}`` with Arabic messages."""
    c = default_constraints(state, constraints)
    violations: list[dict[str, Any]] = []

    budget_weekly = float(state["budget_weekly"])
    cash = float(state["cash_available"])
    cash_floor = float(c.get("cash_floor", 0.0))
    max_chg = float(c["max_change_pct"])
    excluded = set(c.get("excluded_ad_sets") or [])
    pinned = c.get("pinned") or {}
    min_b = c.get("min_budget_per_adset")
    max_b = c.get("max_budget_per_adset")
    max_disc = c.get("max_discount")
    no_disc = set(c.get("no_discount_products") or [])

    active_ids = {g["id"] for g in state["ad_sets"] if g["status"] == "active"} - excluded
    prev_by_id = {g["id"]: float(g.get("spend_last_week", 0.0)) for g in state["ad_sets"]}
    alloc_by_id = {a["ad_set_id"]: a for a in decision.get("allocations", [])}

    status_by_id = {g["id"]: g["status"] for g in state["ad_sets"]}
    seen_ids: set[str] = set()
    for a in decision.get("allocations", []):
        g_id = a["ad_set_id"]
        code = None
        if not math.isfinite(float(a["budget"])):
            code, msg = "NON_FINITE", "ميزانية ليست رقمًا صالحًا."
        elif g_id in seen_ids:
            code, msg = "DUPLICATE_ADSET", "مجموعة إعلانية مكررة في التوزيع."
        elif g_id not in status_by_id:
            code, msg = "UNKNOWN_ADSET", "مجموعة إعلانية غير موجودة في المتجر."
        elif status_by_id[g_id] != "active" and float(a["budget"]) > 0:
            code, msg = "INACTIVE_SPEND", "صرف على مجموعة غير نشطة."
        seen_ids.add(g_id)
        if code:
            violations.append({"code": code, "message_ar": msg, "ad_set_id": g_id})

    matrix = state["attribution"]["matrix"]
    for g_id in active_ids:
        if sum(matrix.get(g_id, {}).values()) > 1.0 + 1e-6:
            violations.append(
                {"code": "ATTRIBUTION_ROW", "message_ar": "حصص الإسناد تتجاوز 100%.", "ad_set_id": g_id}
            )

    total = sum(float(a["budget"]) for a in decision.get("allocations", []))
    if abs(total - budget_weekly) > 1.0 + 1e-6 * budget_weekly:
        violations.append(
            {
                "code": "BUDGET_SUM",
                "message_ar": f"مجموع الميزانيات ({total:.0f}) لا يساوي الميزانية الأسبوعية ({budget_weekly:.0f}).",
            }
        )

    max_spend_cash = max(0.0, cash - cash_floor)
    cash_tolerance = 1.0 + 1e-6 * max_spend_cash
    if budget_weekly > max_spend_cash + cash_tolerance:
        violations.append(
            {
                "code": "CASH_BUDGET_INFEASIBLE",
                "message_ar": (
                    f"الميزانية الأسبوعية ({budget_weekly:.0f}) تتجاوز الكاش المتاح "
                    f"بعد Cash Floor ({max_spend_cash:.0f})."
                ),
            }
        )
    if total > max_spend_cash + cash_tolerance:
        violations.append(
            {
                "code": "CASH_SPEND_CAP",
                "message_ar": (
                    f"إجمالي الصرف ({total:.0f}) يتجاوز الكاش المتاح بعد Cash Floor "
                    f"({max_spend_cash:.0f})."
                ),
            }
        )

    for g_id in active_ids:
        if g_id not in alloc_by_id:
            violations.append(
                {
                    "code": "MISSING_ADSET",
                    "message_ar": f"مجموعة الإعلانات {g_id} غير موجودة في التوزيع.",
                    "ad_set_id": g_id,
                }
            )

    for a in decision.get("allocations", []):
        g_id = a["ad_set_id"]
        b = float(a["budget"])
        if b < -1e-6:
            violations.append(
                {
                    "code": "NEGATIVE_BUDGET",
                    "message_ar": "ميزانية سالبة غير مسموحة.",
                    "ad_set_id": g_id,
                }
            )
        if g_id in excluded and b > 0:
            violations.append(
                {
                    "code": "EXCLUDED_SPEND",
                    "message_ar": "صرف على مجموعة مستبعدة.",
                    "ad_set_id": g_id,
                }
            )
        if g_id in pinned and abs(b - float(pinned[g_id])) > 0.5:
            violations.append(
                {
                    "code": "PIN_MISMATCH",
                    "message_ar": "الميزانية لا تطابق التثبيت المطلوب.",
                    "ad_set_id": g_id,
                }
            )
        prev = prev_by_id.get(g_id, b)
        if prev > 0:
            chg = abs(b - prev) / prev
            if chg > max_chg + 1e-6:
                violations.append(
                    {
                        "code": "MAX_CHANGE",
                        "message_ar": f"تغيير الميزانية {chg*100:.1f}% يتجاوز الحد {max_chg*100:.0f}%.",
                        "ad_set_id": g_id,
                    }
                )
        if min_b is not None and 0 < b < float(min_b):
            violations.append(
                {
                    "code": "MIN_BUDGET",
                    "message_ar": f"الميزانية أقل من الحد الأدنى ({min_b:.0f}).",
                    "ad_set_id": g_id,
                }
            )
        if max_b is not None and b > float(max_b):
            violations.append(
                {
                    "code": "MAX_BUDGET",
                    "message_ar": f"الميزانية تتجاوز الحد الأقصى ({max_b:.0f}).",
                    "ad_set_id": g_id,
                }
            )

    exp_spend = float(decision.get("expected", {}).get("spend", total))
    if abs(exp_spend - total) > 2.0:
        violations.append(
            {
                "code": "EXPECTED_SPEND",
                "message_ar": "حقل المتوقع spend لا يطابق مجموع التوزيعات.",
            }
        )

    if cash < cash_floor:
        violations.append(
            {
                "code": "CASH_FLOOR_STATE",
                "message_ar": f"الكاش المتاح ({cash:.0f}) أقل من الحد الأدنى ({cash_floor:.0f}).",
            }
        )

    options = {p["id"]: p.get("discount_options") for p in state["products"]}
    for d in decision.get("discounts", []):
        pid = d["product_id"]
        disc = float(d["discount"])
        if pid in no_disc and disc > 0:
            violations.append(
                {
                    "code": "NO_DISCOUNT",
                    "message_ar": f"المنتج {pid} ممنوع من الخصومات.",
                }
            )
        if max_disc is not None and disc > float(max_disc) + 1e-9:
            violations.append(
                {
                    "code": "MAX_DISCOUNT",
                    "message_ar": "الخصم يتجاوز الحد المسموح.",
                }
            )
        if disc not in (0, 0.1, 0.2, 0.3):
            violations.append(
                {
                    "code": "DISCOUNT_SET",
                    "message_ar": "الخصم يجب أن يكون من {0,10,20,30}%.",
                }
            )
        if disc > 0 and options.get(pid) is not None and disc not in options[pid]:
            violations.append(
                {"code": "DISCOUNT_OPTIONS", "message_ar": f"الخصم غير متاح للمنتج {pid}."}
            )

    for a in decision.get("allocations", []):
        if not a.get("reason_ar"):
            violations.append(
                {
                    "code": "REASON_AR",
                    "message_ar": "كل توزيع يحتاج سببًا بالعربية.",
                    "ad_set_id": a.get("ad_set_id"),
                }
            )

    return {"passed": len(violations) == 0, "violations": violations}