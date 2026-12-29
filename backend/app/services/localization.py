from __future__ import annotations

from copy import deepcopy
from typing import Any

ALLOCATION_REASONS_EN: dict[str, str] = {
    "equal_split": "Budget is distributed equally across active ad sets.",
    "keep_last_week": "Keep last week's spend without a material change.",
    "scale_winner": "Increase spend on an ad set with strong ROAS.",
    "cut_loser": "Reduce spend because ROAS is below the target threshold.",
    "milp_optimal": "MILP allocation maximizes expected profit while respecting cash and inventory constraints.",
    "milp_capped": "The allocation is capped by the maximum allowed budget change.",
    "cash_floor": "Reduce spend to preserve the required minimum cash balance.",
    "inventory_guard": "Limit expected demand because size-level inventory is constrained.",
    "aggregate_fallback": "Low attribution coverage; this uses account-level aggregate estimates.",
    "rotation": "Rotate products within the ad set because the active group limit is constrained.",
    "pinned": "Budget is fixed according to the customer's approved instruction.",
    "excluded": "This ad set is excluded from budget allocation.",
    "stale_discount": "A discount is suggested to reduce slow-moving inventory.",
    "no_discount": "No discount is recommended because demand does not require one.",
    "oracle": "Oracle reference using actual parameters; for evaluation only.",
    "ROAS_FLOOR": "Reduce spend because return on ad spend is below the required threshold.",
    "STOCK_OK_LOW_REFUSAL": "Inventory coverage is sufficient and refusal is below the store average.",
    "STABLE_DEMAND": "Demand is stable and inventory coverage is sufficient.",
    "demo_equal": "Equal allocation used for demonstration.",
}

VALIDATOR_MESSAGES_EN: dict[str, str] = {
    "BUDGET_SUM": "The total allocated budget does not match the weekly budget.",
    "CASH_BUDGET_INFEASIBLE": "The weekly budget exceeds the cash available after the cash reserve.",
    "CASH_SPEND_CAP": "Total spend exceeds the cash available after the cash reserve.",
    "MISSING_ADSET": "An active ad set is missing from the allocation.",
    "NEGATIVE_BUDGET": "A negative budget is not allowed.",
    "EXCLUDED_SPEND": "An excluded ad set has a non-zero allocation.",
    "PIN_MISMATCH": "The allocation does not match the required fixed budget.",
    "MAX_CHANGE": "The budget change exceeds the allowed limit.",
    "MIN_BUDGET": "The allocation is below the configured minimum budget.",
    "MAX_BUDGET": "The allocation exceeds the configured maximum budget.",
    "EXPECTED_SPEND": "The expected spend does not match the sum of allocations.",
    "CASH_FLOOR_STATE": "Available cash is below the required minimum reserve.",
    "NO_DISCOUNT": "A discount was applied to a product that must not be discounted.",
    "MAX_DISCOUNT": "The discount exceeds the permitted maximum.",
    "DISCOUNT_SET": "The discount must be one of the supported levels: 0%, 10%, 20%, or 30%.",
    "REASON_AR": "Every allocation must include an explanation.",
}

CAUSE_EVIDENCE_EN: dict[str, str] = {
    "reject_rate_up": "The delivery refusal rate is elevated compared with the baseline.",
    "profit_drop": "Weekly profit has declined compared with the previous week.",
    "low_roas": "Return on ad spend is below the target threshold.",
    "cash_pressure": "The available cash position indicates cash-flow pressure.",
    "unknown": "The available metrics do not show a strong signal. Review the source data.",
}

D0_RECOMMENDATIONS_EN: dict[str, str] = {
    "default": "Review the weekly metrics and apply the engine plan only after validating all constraints.",
    "reject_rate_up": "Reduce spend on ad sets with high refusal rates, then review the creative and available sizes.",
}

UPLOAD_MESSAGES_EN: dict[str, str] = {
    "المصدر لم يُرجع كل الصفحات. لم يتم حفظ بيانات جزئية؛ استخدم مزامنة كاملة أو ملف تصدير كامل.": "The source did not return every page. Partial data was not saved. Run a full sync or upload a complete export.",
    "يجب أن تكون البيانات قائمة سجلات.": "The data must be a list of records.",
    "السجل يجب أن يكون كائن بيانات.": "Each record must be a data object.",
    "رقم الطلب مطلوب.": "Order ID is required.",
    "رقم الطلب مكرر داخل الملف.": "The order ID is duplicated in this file.",
    "تاريخ الطلب غير صالح أو غير موجود.": "The order date is missing or invalid.",
    "إجمالي الطلب يجب أن يكون رقمًا غير سالب.": "Order total must be a non-negative number.",
    "رقم الطلب مطلوب في تفاصيل الطلب.": "Order ID is required in order items.",
    "معرّف المنتج مطلوب في تفاصيل الطلب.": "Product ID is required in order items.",
    "المقاس مطلوب؛ أدخل unknown صراحةً عند عدم توفره.": "Size is required. Enter 'unknown' explicitly when it is unavailable.",
    "الكمية يجب أن تكون عددًا صحيحًا أكبر من صفر.": "Quantity must be a positive whole number.",
    "قيمة تفاصيل الطلب يجب أن تكون رقمًا غير سالب.": "Order line total must be a non-negative number.",
    "المقاس مطلوب؛ استخدم unknown إذا لم يتوفر.": "Size is required. Use 'unknown' when unavailable.",
    "كمية المخزون يجب أن تكون عددًا صحيحًا غير سالب.": "Inventory quantity must be a non-negative whole number.",
    "معرّف المنتج مطلوب.": "Product ID is required.",
    "نسبة رسوم التحصيل يجب أن تكون بين 0 و1.": "The COD fee rate must be between 0 and 1.",
    "كل نسبة خصم يجب أن تكون بين 0 و1.": "Each discount rate must be between 0 and 1.",
    "معرّف مجموعة الإعلانات مطلوب.": "Ad set ID is required.",
    "تاريخ الإنفاق الإعلاني غير صالح أو غير موجود.": "The ad spend date is missing or invalid.",
    "الإنفاق الإعلاني يجب أن يكون رقمًا غير سالب.": "Ad spend must be a non-negative number.",
    "رقم الشحنة مطلوب.": "Shipment ID is required.",
    "رقم الطلب المرتبط بالشحنة مطلوب.": "The related order ID is required.",
    "حالة الشحنة مطلوبة.": "Shipment status is required.",
    "الملف لا يحتوي على أي صفوف بيانات.": "The file does not contain any data rows.",
    "يجب توفير عمود ad_set_id أو ad_set_name": "Provide either an ad_set_id or ad_set_name column.",
}

def _format_allocation_reason(code: str, allocation: dict[str, Any]) -> str:
    reason = ALLOCATION_REASONS_EN.get(code)
    if reason:
        return reason
    return "An English explanation is not available for this allocation reason."


def localize_plan(decision: dict[str, Any]) -> dict[str, Any]:
    """Add read-only English display fields without changing persisted decision data."""
    localized = deepcopy(decision)
    for allocation in localized.get("allocations") or []:
        code = str(allocation.get("reason_code") or "")
        allocation["reason_en"] = _format_allocation_reason(code, allocation)
    for discount in localized.get("discounts") or []:
        value = float(discount.get("discount") or 0)
        discount["reason_en"] = (
            f"A {value:.0%} discount is recommended for this product in the weekly plan."
            if value > 0
            else "No discount is recommended for this product."
        )
    validator = localized.get("validator") or {}
    for violation in validator.get("violations") or []:
        code = str(violation.get("code") or "")
        violation["message_en"] = VALIDATOR_MESSAGES_EN.get(
            code, "The plan failed a constraint validation check."
        )
    fallback = localized.get("fallback")
    if isinstance(fallback, dict) and fallback.get("reason"):
        fallback["reason_en"] = (
            "Attribution coverage is below the required threshold; aggregate estimates were used."
            if "70%" in str(fallback.get("reason"))
            or "أقل من" in str(fallback.get("reason"))
            else "A fallback was used. Review the source details before acting."
        )
    return localized


def localize_recommendation_payload(
    *,
    ad_set_id: str,
    payload: dict[str, Any],
) -> dict[str, str]:
    ad_set_name = str(payload.get("ad_set_name") or ad_set_id)
    code = str(payload.get("reason_code") or "")
    return {
        "title_en": f"Budget adjustment for {ad_set_name}",
        "detail_en": ALLOCATION_REASONS_EN.get(
            code, "An English explanation is not available for this recommendation."
        ),
    }


def localize_changelog(action: str, details: dict[str, Any] | None) -> tuple[str, str]:
    details = details or {}
    ad_set_id = str(details.get("ad_set_id") or (details.get("payload") or {}).get("ad_set_name") or "")
    action_labels = {
        "recommendation.approve": "Budget recommendation approved",
        "recommendation.reject": "Budget recommendation rejected",
        "plan.generate": "Weekly plan generated",
        "upload.ingest": "Data import completed",
        "store.cash_balance.update": "Store cash balance updated",
        "connector.configure": "Connector configuration updated",
        "client_message.submit": "Customer message submitted for approval",
    }
    action_en = action_labels.get(action, "Store activity recorded")
    if ad_set_id and action.startswith("recommendation."):
        summary_en = f"{action_en}: {ad_set_id}"
    elif action == "plan.generate":
        summary_en = f"{action_en} for week {details.get('week_start', '')}".strip()
    elif action == "upload.ingest":
        summary_en = f"{action_en}: {details.get('kind', 'data')} ({details.get('rows', 0)} rows)"
    elif action == "connector.configure":
        summary_en = f"{action_en}: {details.get('connector', 'connector')}"
    elif action == "client_message.submit":
        summary_en = action_en
    elif details.get("summary"):
        summary_en = "Original-language summary: " + str(details["summary"])
    elif details.get("note"):
        summary_en = "Original-language note: " + str(details["note"])
    else:
        summary_en = action_en
    return action_en, summary_en


def upload_error_english(error: dict[str, Any]) -> dict[str, Any]:
    localized = dict(error)
    message_ar = str(localized.get("message_ar") or "")
    localized["message_en"] = UPLOAD_MESSAGES_EN.get(
        message_ar, "The uploaded data did not pass validation. Review this row and column."
    )
    localized["location_en"] = (
        f"Row {localized['row']}" if localized.get("row") is not None else "File"
    )
    return localized


HTTP_ERRORS_EN: dict[str, str] = {
    "بيانات الدخول غير صحيحة": "The email or password is incorrect.",
    "غير مصرح": "You are not authorized to perform this action.",
    "لا توجد بيانات متجر فعلية": "No real store data is available yet.",
    "لا توجد خطة محفوظة لهذا الأسبوع.": "No saved plan exists for this week.",
    "التوصية غير موجودة": "The recommendation could not be found.",
    "الملاحظة مطلوبة عند الرفض": "A rejection note is required.",
    "EasyOrders يحتاج access_token.": "EasyOrders requires an access token.",
    "خدمة الوكلاء غير متاحة حاليًا.": "The agent service is currently unavailable.",
    "خدمة تحويل الرسائل إلى قيود غير متاحة حاليًا.": "The customer-constraint service is currently unavailable.",
    "تم حظر الطلب بواسطة فحص الأمان.": "The request was blocked by the safety checks.",
    "تم حظر الرسالة لأسباب أمنية.": "The message was blocked by the safety checks.",
}


def localize_http_error(detail: Any) -> str:
    """Return a safe English error without exposing structured internal details."""
    if isinstance(detail, str):
        exact = HTTP_ERRORS_EN.get(detail)
        if exact:
            return exact
        lowered = detail.casefold()
        if "غير صالح" in detail or "مطلوب" in detail or "ناقص" in detail:
            return "The request contains missing or invalid information. Review the submitted fields."
        if "غير متاح" in detail or "فشل" in detail or "تعذر" in detail:
            return "The request could not be completed. Please try again or contact support."
        if "يتجاوز الحد المسموح" in detail:
            return "The uploaded file exceeds the permitted size limit."
        if "لا يمكن تغيير توصية حالتها الحالية" in detail:
            return "This recommendation has already been resolved and cannot be changed again."
        if "مرفوض" in detail or "حظر" in detail:
            return "The request was rejected by the applicable safety or validation rules."
        if "الشهر يجب أن يكون بصيغة" in detail:
            return "Month must use YYYY-MM format."
        return "The request could not be completed. Please review the input and try again."
    if isinstance(detail, (dict, list)):
        return "The request contains invalid or incomplete data. Review the submitted fields."
    return "The request could not be completed. Please try again."
