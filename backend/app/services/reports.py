from __future__ import annotations

import io
from datetime import date
from typing import Any

from jinja2 import Template
from sqlmodel import Session, select

from backend.app.models import Store, StoreDataSnapshot

MONTHLY_TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head><meta charset="utf-8"/><title>تقرير شهري — {{ store_name }}</title>
<style>body{font-family:Tahoma,sans-serif;margin:2rem;} table{border-collapse:collapse;width:100%} td,th{border:1px solid #ccc;padding:8px}</style>
</head>
<body>
<h1>تقرير شهري — {{ month }}</h1>
<h2>{{ store_name }}</h2>
<p>الفترة: {{ month }}. تم احتساب المؤشرات من سجلات المتجر التي تقع تواريخها داخل الشهر.</p>
<ul>
<li>صافي الربح التشغيلي التقديري بعد الشحن والرفض والإعلانات: {{ profit_after_refusal }}</li>
<li>الكاش المحصل المسجل: {{ cash_collected }}</li>
<li>حالات نفاد المخزون التي تم تجنبها: {{ stockouts_avoided }}</li>
<li>مقارنة Holdout: {{ holdout_comparison }}</li>
</ul>
<table><tr><th>المؤشر</th><th>القيمة</th></tr>
{% for row in rows %}<tr><td>{{ row.label }}</td><td>{{ row.value }}</td></tr>{% endfor %}
</table>
</body></html>"""
)


def monthly_report(session: Session, store: Store, month: str, fmt: str) -> tuple[bytes, str, str]:
    try:
        first_day = date.fromisoformat(f"{month}-01")
    except ValueError as exc:
        raise ValueError("الشهر يجب أن يكون بصيغة YYYY-MM") from exc
    if first_day.strftime("%Y-%m") != month:
        raise ValueError("الشهر يجب أن يكون بصيغة YYYY-MM")

    snapshot = session.exec(
        select(StoreDataSnapshot).where(
            StoreDataSnapshot.tenant_id == store.tenant_id,
            StoreDataSnapshot.store_id == store.id,
        )
    ).first()
    payload = snapshot.payload if snapshot else {}
    orders = [
        order for order in payload.get("orders") or []
        if str(order.get("order_date") or "")[:7] == month
    ]
    order_ids = {
        str(order.get("id") or order.get("order_id"))
        for order in orders if order.get("id") or order.get("order_id")
    }

    shipments: dict[str, list[dict[str, Any]]] = {}
    for shipment in payload.get("shipments") or []:
        order_id = str(shipment.get("order_id") or "")
        if order_id in order_ids:
            shipments.setdefault(order_id, []).append(shipment)

    delivered_ids: set[str] = set()
    refused_ids: set[str] = set()
    returned_ids: set[str] = set()
    for order_id, entries in shipments.items():
        statuses = [str(entry.get("status") or "").lower() for entry in entries]
        if any("return" in status or "مرتج" in status for status in statuses):
            returned_ids.add(order_id)
        elif any("refus" in status or "رفض" in status for status in statuses):
            refused_ids.add(order_id)
        elif any("deliver" in status and "undeliver" not in status for status in statuses):
            delivered_ids.add(order_id)

    by_id = {str(order.get("id") or order.get("order_id")): order for order in orders}
    sales_total = sum(float(order.get("total") or 0) for order in orders)
    cash_values = [
        float(by_id[order_id]["cash_collected"])
        for order_id in delivered_ids
        if order_id in by_id and by_id[order_id].get("cash_collected") not in (None, "")
    ]
    cash_is_complete = bool(delivered_ids) and len(cash_values) == len(delivered_ids)
    cash_collected = sum(cash_values) if cash_is_complete else None

    ad_spend = sum(
        float(row.get("spend") or 0)
        for row in payload.get("ad_spend") or []
        if str(row.get("date") or "")[:7] == month
    )
    profit = _profit_after_refusal(
        orders=orders,
        payload=payload,
        delivered_ids=delivered_ids,
        refused_ids=refused_ids,
        returned_ids=returned_ids,
        ad_spend=ad_spend,
    )
    status_ids = delivered_ids | refused_ids | returned_ids
    refusal_rate = len(refused_ids) / len(status_ids) if status_ids else None

    rows = [
        {"label": "عدد الأوردرات", "value": len(orders)},
        {"label": "إجمالي قيمة الأوردرات", "value": round(sales_total, 2)},
        {"label": "إنفاق الإعلانات", "value": round(ad_spend, 2)},
        {"label": "عدد الأوردرات المسلّمة", "value": len(delivered_ids)},
        {"label": "عدد الأوردرات المرفوضة", "value": len(refused_ids)},
        {"label": "عدد الأوردرات المرتجعة", "value": len(returned_ids)},
        {"label": "معدل الرفض للحالات المعروفة", "value": f"{refusal_rate*100:.1f}%" if refusal_rate is not None else "غير متاح"},
    ]
    context = {
        "store_name": store.name,
        "month": month,
        "profit_after_refusal": f"{profit:,.2f} جنيه" if profit is not None else "غير متاح — بيانات التكلفة أو حالة الشحن غير مكتملة",
        "cash_collected": f"{cash_collected:,.2f} جنيه" if cash_collected is not None else "غير متاح — لا توجد قيمة تحصيل فعلية كاملة لكل الأوردرات المسلّمة",
        "stockouts_avoided": "غير متاح — لا توجد أحداث موثقة لهذا المؤشر",
        "holdout_comparison": "غير متاح — لا توجد نتائج Holdout مرتبطة بهذا المتجر والشهر",
        "rows": rows,
    }
    html = MONTHLY_TEMPLATE.render(**context)
    if fmt == "html":
        return html.encode("utf-8"), "text/html; charset=utf-8", f"report-{month}.html"
    return _html_to_pdf(html), "application/pdf", f"report-{month}.pdf"


def _profit_after_refusal(
    *,
    orders: list[dict[str, Any]],
    payload: dict[str, Any],
    delivered_ids: set[str],
    refused_ids: set[str],
    returned_ids: set[str],
    ad_spend: float,
) -> float | None:
    order_map = {
        str(order.get("id") or order.get("order_id")): order for order in orders
    }
    if not orders or returned_ids or set(order_map) != (delivered_ids | refused_ids):
        return None

    products = {
        str(product.get("id") or product.get("product_id")): product
        for product in payload.get("products") or []
    }
    items_by_order: dict[str, list[dict[str, Any]]] = {}
    for item in payload.get("order_items") or []:
        items_by_order.setdefault(str(item.get("order_id")), []).append(item)
    if not products or not items_by_order:
        return None

    profit = -ad_spend
    for order_id, order in order_map.items():
        items = items_by_order.get(order_id)
        if not items:
            return None
        total_qty = sum(max(1, int(item.get("quantity") or 1)) for item in items)
        for item in items:
            product = products.get(str(item.get("product_id") or ""))
            if not product:
                return None
            required = ("unit_cost", "ship_cost", "refusal_cost", "cod_fee_rate")
            if any(product.get(field) in (None, "") for field in required):
                return None
            quantity = max(1, int(item.get("quantity") or 1))
            revenue = float(item.get("line_total") or 0)
            if not revenue:
                revenue = float(order.get("total") or 0) * quantity / total_qty
            profit -= float(product["ship_cost"]) * quantity
            if order_id in delivered_ids:
                profit += revenue
                profit -= float(product["unit_cost"]) * quantity
                profit -= revenue * float(product["cod_fee_rate"])
            else:
                profit -= float(product["refusal_cost"]) * quantity
    return round(profit, 2)


def _html_to_pdf(html: str) -> bytes:
    try:
        from weasyprint import HTML

        return HTML(string=html).write_pdf()
    except Exception:  # noqa: BLE001
        from xhtml2pdf import pisa

        output = io.BytesIO()
        pisa.CreatePDF(html, dest=output, encoding="utf-8")
        return output.getvalue()
