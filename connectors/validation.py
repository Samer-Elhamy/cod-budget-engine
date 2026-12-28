"""Validation gates for canonical commerce and marketing payloads."""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _valid_date(value: Any) -> bool:
    if not value:
        return False
    raw = str(value).strip()
    try:
        date.fromisoformat(raw[:10])
        return True
    except ValueError:
        try:
            datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return True
        except ValueError:
            return False


def _error(kind: str, index: int, field: str, message: str) -> dict[str, Any]:
    return {
        "kind": kind,
        "row": index + 1,
        "column": field,
        "location": f"صف {index + 1}",
        "message_ar": message,
    }


def validate_bundle(bundle: Any) -> list[dict[str, Any]]:
    """Return row-level validation errors without mutating the input bundle."""
    data = bundle.as_dict() if hasattr(bundle, "as_dict") else dict(bundle or {})
    errors: list[dict[str, Any]] = []
    meta = data.get("meta") or {}
    if isinstance(meta, dict) and meta.get("truncated"):
        errors.append({
            "kind": "bundle",
            "row": None,
            "column": "pagination",
            "location": "المزامنة",
            "message_ar": "المصدر لم يُرجع كل الصفحات. لم يتم حفظ بيانات جزئية؛ استخدم مزامنة كاملة أو ملف تصدير كامل.",
        })

    def rows(kind: str) -> list[dict[str, Any]]:
        value = data.get(kind) or []
        if not isinstance(value, list):
            errors.append(_error(kind, 0, kind, "يجب أن تكون البيانات قائمة سجلات."))
            return []
        for index, row in enumerate(value):
            if not isinstance(row, dict):
                errors.append(_error(kind, index, kind, "السجل يجب أن يكون كائن بيانات."))
        return [row for row in value if isinstance(row, dict)]

    seen_orders: set[str] = set()
    for index, row in enumerate(rows("orders")):
        order_id = str(row.get("id") or row.get("order_id") or "").strip()
        if not order_id:
            errors.append(_error("orders", index, "order_id", "رقم الطلب مطلوب."))
        elif order_id in seen_orders:
            errors.append(_error("orders", index, "order_id", "رقم الطلب مكرر داخل الملف."))
        seen_orders.add(order_id)
        if not _valid_date(row.get("order_date") or row.get("created_at")):
            errors.append(_error("orders", index, "order_date", "تاريخ الطلب غير صالح أو غير موجود."))
        total = _number(row.get("total"))
        if total is None or total < 0:
            errors.append(_error("orders", index, "total", "إجمالي الطلب يجب أن يكون رقمًا غير سالب."))

    for index, row in enumerate(rows("order_items")):
        if not str(row.get("order_id") or "").strip():
            errors.append(_error("order_items", index, "order_id", "رقم الطلب مطلوب في تفاصيل الطلب."))
        if not str(row.get("product_id") or "").strip():
            errors.append(_error("order_items", index, "product_id", "معرّف المنتج مطلوب في تفاصيل الطلب."))
        if not str(row.get("size") or "").strip():
            errors.append(_error("order_items", index, "size", "المقاس مطلوب؛ أدخل unknown صراحةً عند عدم توفره."))
        quantity = _number(row.get("quantity"))
        if quantity is None or quantity <= 0 or not quantity.is_integer():
            errors.append(_error("order_items", index, "quantity", "الكمية يجب أن تكون عددًا صحيحًا أكبر من صفر."))
        if row.get("line_total") not in (None, ""):
            line_total = _number(row.get("line_total"))
            if line_total is None or line_total < 0:
                errors.append(_error("order_items", index, "line_total", "قيمة تفاصيل الطلب يجب أن تكون رقمًا غير سالب."))

    for index, row in enumerate(rows("inventory")):
        if not str(row.get("product_id") or "").strip():
            errors.append(_error("inventory", index, "product_id", "معرّف المنتج مطلوب."))
        if not str(row.get("size") or "").strip():
            errors.append(_error("inventory", index, "size", "المقاس مطلوب؛ استخدم unknown إذا لم يتوفر."))
        quantity = _number(row.get("quantity"))
        if quantity is None or quantity < 0 or not quantity.is_integer():
            errors.append(_error("inventory", index, "quantity", "كمية المخزون يجب أن تكون عددًا صحيحًا غير سالب."))

    for index, row in enumerate(rows("products")):
        if not str(row.get("id") or row.get("product_id") or "").strip():
            errors.append(_error("products", index, "product_id", "معرّف المنتج مطلوب."))
        for field in ("price", "unit_cost", "ship_cost", "refusal_cost", "cod_fee_rate", "stale_value"):
            number = _number(row.get(field))
            if number is None or number < 0:
                errors.append(_error("products", index, field, f"قيمة {field} يجب أن تكون رقمًا غير سالب."))
        rate = _number(row.get("cod_fee_rate"))
        if rate is not None and rate > 1:
            errors.append(_error("products", index, "cod_fee_rate", "نسبة رسوم التحصيل يجب أن تكون بين 0 و1."))
        discounts = row.get("discount_options") or []
        if isinstance(discounts, str):
            try:
                discounts = [float(part.strip()) for part in discounts.replace("|", ",").split(",") if part.strip()]
            except ValueError:
                discounts = [float("nan")]
        for discount in discounts:
            number = _number(discount)
            if number is None or not 0 <= number <= 1:
                errors.append(_error("products", index, "discount_options", "كل نسبة خصم يجب أن تكون بين 0 و1."))

    for index, row in enumerate(rows("ad_spend")):
        if not str(row.get("ad_set_id") or row.get("ad_set_name") or "").strip():
            errors.append(_error("ad_spend", index, "ad_set_id", "معرّف مجموعة الإعلانات مطلوب."))
        if not _valid_date(row.get("date")):
            errors.append(_error("ad_spend", index, "date", "تاريخ الإنفاق الإعلاني غير صالح أو غير موجود."))
        spend = _number(row.get("spend"))
        if spend is None or spend < 0:
            errors.append(_error("ad_spend", index, "spend", "الإنفاق الإعلاني يجب أن يكون رقمًا غير سالب."))

    for index, row in enumerate(rows("shipments")):
        if not str(row.get("shipment_id") or "").strip():
            errors.append(_error("shipments", index, "shipment_id", "رقم الشحنة مطلوب."))
        if not str(row.get("order_id") or "").strip():
            errors.append(_error("shipments", index, "order_id", "رقم الطلب المرتبط بالشحنة مطلوب."))
        if not str(row.get("status") or "").strip():
            errors.append(_error("shipments", index, "status", "حالة الشحنة مطلوبة."))

    return errors
