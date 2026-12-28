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

    all_adset_ids = {g["id"] for g in state["ad_sets"]}
    active_ids = {g["id"] for g in state["ad_sets"] if g["status"] == "active"} - excluded
    prev_by_id = {g["id"]: float(g.get("spend_last_week", 0.0)) for g in state["ad_sets"]}
    allocation_rows = decision.get("allocations", [])
    allocation_ids = [row.get("ad_set_id") for row in allocation_rows]
    alloc_by_id = {
        row["ad_set_id"]: row
        for row in allocation_rows
        if row.get("ad_set_id") is not None
    }

    if len(allocation_ids) != len(set(allocation_ids)):
        violations.append({
            "code": "DUPLICATE_ADSET",
            "message_ar": "يوجد تكرار لمجموعة إعلانية في التوزيع.",
        })
    for ad_set_id in allocation_ids:
        if ad_set_id not in all_adset_ids:
            violations.append({
                "code": "UNKNOWN_ADSET",
                "message_ar": f"مجموعة الإعلانات {ad_set_id} غير موجودة في المتجر.",
                "ad_set_id": str(ad_set_id),
            })
        elif ad_set_id not in active_ids:
            violations.append({
                "code": "INACTIVE_ADSET",
                "message_ar": f"لا يجوز تخصيص ميزانية لمجموعة غير نشطة أو مستبعدة: {ad_set_id}.",
                "ad_set_id": str(ad_set_id),
            })

    total = sum(float(a["budget"]) for a in decision.get("allocations", []))
    if abs(total - budget_weekly) > 1.0 + 1e-6 * budget_weekly:
        violations.append(
            {
                "code": "BUDGET_SUM",
                "message_ar": f"مجموع الميزانيات ({total:.0f}) لا يساوي الميزانية الأسبوعية ({budget_weekly:.0f}).",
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
        try:
            b = float(a["budget"])
            previous_value = float(a.get("prev_budget", 0.0))
            change_value = float(a.get("change_pct", 0.0))
        except (TypeError, ValueError):
            b = previous_value = change_value = math.nan
        if not all(math.isfinite(value) for value in (b, previous_value, change_value)):
            violations.append({
                "code": "NON_FINITE_ALLOCATION",
                "message_ar": "قيمة الميزانية أو التغيير ليست رقمًا صالحًا.",
                "ad_set_id": str(g_id),
            })
            continue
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
    cash_spend_cap = max(0.0, cash - cash_floor)
    if total > cash_spend_cap + 1e-6:
        violations.append({
            "code": "CASH_SPEND_CAP",
            "message_ar": (
                f"إجمالي الصرف ({total:.0f}) يتجاوز الكاش المتاح بعد حد الأمان "
                f"({cash_spend_cap:.0f})."
            ),
        })

    inv = {p["id"]: p["sizes"] for p in state["products"]}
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
        if pid in inv and sum(inv[pid].values()) <= 0 and disc == 0:
            pass  # stockout handled in MILP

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