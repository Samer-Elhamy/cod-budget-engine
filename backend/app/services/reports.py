from __future__ import annotations

import io
from datetime import date
from typing import Any

from jinja2 import Environment
from sqlmodel import Session, select

from backend.app.models import Store, StoreDataSnapshot

MONTHLY_TEMPLATE = Environment(autoescape=True).from_string(
    """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head><meta charset="utf-8"/><title>تقرير شهري — {{ store_name }}</title>
<style>body{font-family:Tahoma,sans-serif;margin:2rem;}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:8px;text-align:right}.muted{color:#666}</style>
</head>
<body>
<h1>تقرير شهري — {{ month }}</h1>
<h2>{{ store_name }}</h2>
<p>الفترة: {{ month }}. يتم فصل القيم الفعلية عن القيم التي لا تسمح البيانات بحسابها.</p>
<ul>
<li>إجمالي قيمة الطلبات المسجلة (قبل التسويات): {{ gross_sales }}</li>
<li>صافي الربح التشغيلي التقديري: {{ profit_after_refusal }}</li>
<li>الكاش المحصل من الطلبات المسلّمة: {{ cash_collected }}</li>
<li>نسبة الرفض من الحالات المعروفة: {{ refusal_rate }}</li>
<li>تغطية حالات الشحن: {{ shipment_coverage }}</li>
<li>حالات نفاد المخزون التي تم تجنبها: {{ stockouts_avoided }}</li>
<li>مقارنة Holdout: {{ holdout_comparison }}</li>
</ul>
{% if profit_note %}<p class="muted">{{ profit_note }}</p>{% endif %}
<table><tr><th>المؤشر</th><th>القيمة</th></tr>
{% for row in rows %}<tr><td>{{ row.label }}</td><td>{{ row.value }}</td></tr>{% endfor %}
</table>
</body></html>"""
)

MONTHLY_TEMPLATE_EN = Environment(autoescape=True).from_string(
    """<!DOCTYPE html>
<html lang="en" dir="ltr">
<head><meta charset="utf-8"/><title>Monthly report — {{ store_name }}</title>
<style>body{font-family:Arial,sans-serif;margin:2rem;direction:ltr;text-align:left}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:8px;text-align:left}.muted{color:#666}</style>
</head>
<body>
<h1>Monthly report — {{ month }}</h1>
<h2>{{ store_name }}</h2>
<p>Period: {{ month }}. Actual values are separated from values that cannot be calculated from the available data.</p>
<ul>
<li>Recorded gross order value (before adjustments): {{ gross_sales }}</li>
<li>Estimated operating profit: {{ profit_after_refusal }}</li>
<li>Cash collected from delivered orders: {{ cash_collected }}</li>
<li>Refusal rate among known outcomes: {{ refusal_rate }}</li>
<li>Shipment status coverage: {{ shipment_coverage }}</li>
<li>Stockouts avoided: {{ stockouts_avoided }}</li>
<li>Holdout comparison: {{ holdout_comparison }}</li>
</ul>
{% if profit_note %}<p class="muted">{{ profit_note }}</p>{% endif %}
<table><tr><th>Metric</th><th>Value</th></tr>
{% for row in rows %}<tr><td>{{ row.label }}</td><td>{{ row.value }}</td></tr>{% endfor %}
</table>
</body></html>"""
)


PROFIT_NOTES_EN = {
    "لم يتم عرض ربح تقديري لأن بيانات المرتجعات لا تتضمن حتى الآن مبالغ الاسترداد وتكلفة معالجة المرتجع وكميات المخزون المستردة.": "Estimated profit is withheld because return data does not yet include refund amounts, return-handling costs, and restocked quantities.",
    "لم يتم عرض ربح تقديري لأن حالة الشحن غير مكتملة لكل الطلبات.": "Estimated profit is withheld because shipment status is incomplete for one or more orders.",
    "لم يتم عرض ربح تقديري لأن بيانات المنتجات أو تفاصيل الطلبات غير مكتملة.": "Estimated profit is withheld because product or order-line data is incomplete.",
    "لم يتم عرض ربح تقديري لأن بعض الطلبات لا تحتوي على تفاصيل المنتجات.": "Estimated profit is withheld because some orders do not include product line items.",
    "لم يتم عرض ربح تقديري لأن تكلفة أحد المنتجات غير موجودة.": "Estimated profit is withheld because a product cost is missing.",
    "لم يتم عرض ربح تقديري لأن حقول التكلفة أو رسوم التحصيل غير مكتملة.": "Estimated profit is withheld because cost or cash-on-delivery fee fields are incomplete.",
}


def _classify_status(raw: Any) -> str | None:
    value = str(raw or "").strip().casefold()
    if any(token in value for token in ("return", "مرتج")):
        return "returned"
    if any(token in value for token in ("refus", "رفض")):
        return "refused"
    if ("deliver" in value and "undeliver" not in value) or "fulfilled" in value or "completed" in value or "تم التسليم" in value:
        return "delivered"
    return None


def _order_statuses(orders: list[dict[str, Any]], shipments: list[dict[str, Any]]) -> dict[str, str | None]:
    events: dict[str, list[tuple[str, int, str | None]]] = {}
    for index, shipment in enumerate(shipments):
        order_id = str(shipment.get("order_id") or "").strip()
        if not order_id:
            continue
        stamp = str(
            shipment.get("updated_at")
            or shipment.get("created_at")
            or shipment.get("delivered_at")
            or ""
        )
        events.setdefault(order_id, []).append((stamp, index, _classify_status(shipment.get("status"))))
    statuses: dict[str, str | None] = {}
    for order in orders:
        order_id = str(order.get("id") or order.get("order_id") or "")
        if not order_id:
            continue
        rows = events.get(order_id) or []
        statuses[order_id] = (
            max(rows, key=lambda item: (item[0], item[1]))[2]
            if rows
            else _classify_status(order.get("shipping_status") or order.get("status"))
        )
    return statuses


def monthly_report(
    session: Session, store: Store, month: str, fmt: str, language: str = "ar"
) -> tuple[bytes, str, str]:
    try:
        first_day = date.fromisoformat(f"{month}-01")
    except ValueError as exc:
        raise ValueError("Month must use YYYY-MM format." if language == "en" else "الشهر يجب أن يكون بصيغة YYYY-MM") from exc
    if first_day.strftime("%Y-%m") != month:
        raise ValueError("Month must use YYYY-MM format." if language == "en" else "الشهر يجب أن يكون بصيغة YYYY-MM")

    snapshot = session.exec(
        select(StoreDataSnapshot).where(
            StoreDataSnapshot.tenant_id == store.tenant_id,
            StoreDataSnapshot.store_id == store.id,
        )
    ).first()
    payload = snapshot.payload if snapshot else {}
    orders = [
        order for order in payload.get("orders") or []
        if str(order.get("order_date") or order.get("created_at") or "")[:7] == month
    ]
    shipments = payload.get("shipments") or []
    order_ids = {
        str(order.get("id") or order.get("order_id"))
        for order in orders
        if order.get("id") or order.get("order_id")
    }
    statuses = _order_statuses(orders, [
        row for row in shipments if str(row.get("order_id") or "") in order_ids
    ])
    delivered_ids = {oid for oid, status in statuses.items() if status == "delivered"}
    refused_ids = {oid for oid, status in statuses.items() if status == "refused"}
    returned_ids = {oid for oid, status in statuses.items() if status == "returned"}
    known_ids = delivered_ids | refused_ids | returned_ids
    by_id = {
        str(order.get("id") or order.get("order_id")): order
        for order in orders
        if order.get("id") or order.get("order_id")
    }

    gross_sales = sum(float(order.get("total") or 0) for order in orders)
    cash_values = [
        float(by_id[oid]["cash_collected"])
        for oid in delivered_ids
        if oid in by_id and by_id[oid].get("cash_collected") not in (None, "")
    ]
    cash_complete = bool(delivered_ids) and len(cash_values) == len(delivered_ids)
    cash_collected = sum(cash_values) if cash_complete else None

    ad_spend = sum(
        float(row.get("spend") or 0)
        for row in payload.get("ad_spend") or []
        if str(row.get("date") or "")[:7] == month
    )
    profit, profit_note = _profit_after_refusal(
        orders=orders,
        payload=payload,
        delivered_ids=delivered_ids,
        refused_ids=refused_ids,
        returned_ids=returned_ids,
        ad_spend=ad_spend,
    )
    refusal_rate = len(refused_ids) / len(known_ids) if known_ids else None
    shipment_coverage = len(known_ids) / len(by_id) if by_id else 0.0

    currency_suffix = "EGP" if language == "en" else "جنيه"
    unavailable = "Not available" if language == "en" else "غير متاح"
    rows = (
        [
            {"label": "Recorded orders", "value": len(orders)},
            {"label": "Delivered orders", "value": len(delivered_ids)},
            {"label": "Refused orders", "value": len(refused_ids)},
            {"label": "Returned orders", "value": len(returned_ids)},
            {"label": "Orders with unresolved status", "value": len(by_id) - len(known_ids)},
            {"label": "Gross order value", "value": f"{gross_sales:,.2f} {currency_suffix}"},
            {"label": "Advertising spend", "value": f"{ad_spend:,.2f} {currency_suffix}"},
            {"label": "Refusal rate among known outcomes", "value": f"{refusal_rate * 100:.1f}%" if refusal_rate is not None else unavailable},
        ]
        if language == "en"
        else [
            {"label": "عدد الطلبات المسجلة", "value": len(orders)},
            {"label": "الطلبات المسلّمة", "value": len(delivered_ids)},
            {"label": "الطلبات المرفوضة", "value": len(refused_ids)},
            {"label": "الطلبات المرتجعة", "value": len(returned_ids)},
            {"label": "الطلبات بحالة غير محسومة", "value": len(by_id) - len(known_ids)},
            {"label": "إجمالي قيمة الطلبات", "value": f"{gross_sales:,.2f} {currency_suffix}"},
            {"label": "إنفاق الإعلانات", "value": f"{ad_spend:,.2f} {currency_suffix}"},
            {"label": "نسبة الرفض من الحالات المعروفة", "value": f"{refusal_rate * 100:.1f}%" if refusal_rate is not None else unavailable},
        ]
    )
    if language == "en":
        context = {
            "store_name": store.name,
            "month": month,
            "gross_sales": f"{gross_sales:,.2f} EGP",
            "profit_after_refusal": f"{profit:,.2f} EGP" if profit is not None else unavailable,
            "profit_note": PROFIT_NOTES_EN.get(profit_note, "Estimated profit cannot be calculated from the available source data." if profit_note else None),
            "cash_collected": f"{cash_collected:,.2f} EGP" if cash_collected is not None else "Not available — a complete actual collection amount is missing for one or more delivered orders.",
            "refusal_rate": f"{refusal_rate * 100:.1f}%" if refusal_rate is not None else unavailable,
            "shipment_coverage": f"{shipment_coverage * 100:.1f}%",
            "stockouts_avoided": "Not available — no recorded events exist for this metric.",
            "holdout_comparison": "Not available — no Holdout results are linked to this store and month.",
            "rows": rows,
        }
        html = MONTHLY_TEMPLATE_EN.render(**context)
    else:
        context = {
            "store_name": store.name,
            "month": month,
            "gross_sales": f"{gross_sales:,.2f} جنيه",
            "profit_after_refusal": f"{profit:,.2f} جنيه" if profit is not None else unavailable,
            "profit_note": profit_note,
            "cash_collected": f"{cash_collected:,.2f} جنيه" if cash_collected is not None else "غير متاح — لا توجد قيمة تحصيل فعلية كاملة لكل الطلبات المسلّمة",
            "refusal_rate": f"{refusal_rate * 100:.1f}%" if refusal_rate is not None else unavailable,
            "shipment_coverage": f"{shipment_coverage * 100:.1f}%",
            "stockouts_avoided": "غير متاح — لا توجد أحداث موثقة لهذا المؤشر",
            "holdout_comparison": "غير متاح — لا توجد نتائج Holdout مرتبطة بهذا المتجر والشهر",
            "rows": rows,
        }
        html = MONTHLY_TEMPLATE.render(**context)
    language_suffix = "" if language == "ar" else "-en"
    if fmt == "html":
        return html.encode("utf-8"), "text/html; charset=utf-8", f"report-{month}{language_suffix}.html"
    return _html_to_pdf(html), "application/pdf", f"report-{month}{language_suffix}.pdf"


def _profit_after_refusal(
    *,
    orders: list[dict[str, Any]],
    payload: dict[str, Any],
    delivered_ids: set[str],
    refused_ids: set[str],
    returned_ids: set[str],
    ad_spend: float,
) -> tuple[float | None, str | None]:
    order_map = {
        str(order.get("id") or order.get("order_id")): order
        for order in orders
        if order.get("id") or order.get("order_id")
    }
    classified = delivered_ids | refused_ids | returned_ids
    if not orders or returned_ids:
        return None, "لم يتم عرض ربح تقديري لأن بيانات المرتجعات لا تتضمن حتى الآن مبالغ الاسترداد وتكلفة معالجة المرتجع وكميات المخزون المستردة."
    if set(order_map) != classified:
        return None, "لم يتم عرض ربح تقديري لأن حالة الشحن غير مكتملة لكل الطلبات."
    products = {
        str(product.get("id") or product.get("product_id")): product
        for product in payload.get("products") or []
    }
    items_by_order: dict[str, list[dict[str, Any]]] = {}
    for item in payload.get("order_items") or []:
        items_by_order.setdefault(str(item.get("order_id")), []).append(item)
    if not products or not items_by_order:
        return None, "لم يتم عرض ربح تقديري لأن بيانات المنتجات أو تفاصيل الطلبات غير مكتملة."

    profit = -ad_spend
    for order_id, order in order_map.items():
        items = items_by_order.get(order_id)
        if not items:
            return None, "لم يتم عرض ربح تقديري لأن بعض الطلبات لا تحتوي على تفاصيل المنتجات."
        total_qty = sum(max(1, int(item.get("quantity") or 1)) for item in items)
        for item in items:
            product = products.get(str(item.get("product_id") or ""))
            if not product:
                return None, "لم يتم عرض ربح تقديري لأن تكلفة أحد المنتجات غير موجودة."
            required = ("unit_cost", "ship_cost", "refusal_cost", "cod_fee_rate")
            if any(product.get(field) in (None, "") for field in required):
                return None, "لم يتم عرض ربح تقديري لأن حقول التكلفة أو رسوم التحصيل غير مكتملة."
            quantity = max(1, int(item.get("quantity") or 1))
            revenue = float(item.get("line_total") or 0)
            if not revenue:
                revenue = float(order.get("total") or 0) * quantity / max(1, total_qty)
            profit -= float(product["ship_cost"]) * quantity
            if order_id in delivered_ids:
                profit += revenue
                profit -= float(product["unit_cost"]) * quantity
                profit -= revenue * float(product["cod_fee_rate"])
            else:
                profit -= float(product["refusal_cost"]) * quantity
    return round(profit, 2), None


def _html_to_pdf(html: str) -> bytes:
    try:
        from weasyprint import HTML

        return HTML(string=html).write_pdf()
    except Exception:  # noqa: BLE001
        from xhtml2pdf import pisa

        output = io.BytesIO()
        pisa.CreatePDF(html, dest=output, encoding="utf-8")
        return output.getvalue()
