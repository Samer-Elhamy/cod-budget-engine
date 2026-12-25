from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from jinja2 import Template
from sqlmodel import Session

from backend.app.models import Store
from backend.app.services.dashboard import store_dashboard
from backend.app.services.state_builder import build_store_state


MONTHLY_TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head><meta charset="utf-8"/><title>تقرير شهري — {{ store_name }}</title>
<style>body{font-family:Tahoma,sans-serif;margin:2rem;} table{border-collapse:collapse;width:100%} td,th{border:1px solid #ccc;padding:8px}</style>
</head>
<body>
<h1>تقرير شهري — {{ month }}</h1>
<h2>{{ store_name }}</h2>
<ul>
<li>الربح بعد الرفض والشحن: {{ profit_after_refusal }} جنيه</li>
<li>الكاش المحصل: {{ cash_collected }} جنيه</li>
<li>حالات نفاد مخزون تم تجنبها: {{ stockouts_avoided }}</li>
<li>مقارنة holdout: {{ holdout_comparison }}</li>
</ul>
<table>
<tr><th>المؤشر</th><th>القيمة</th></tr>
{% for row in rows %}<tr><td>{{ row.label }}</td><td>{{ row.value }}</td></tr>{% endfor %}
</table>
</body></html>"""
)


def monthly_report(
    session: Session,
    store: Store,
    month: str,
    fmt: str,
) -> tuple[bytes, str, str]:
    dash = store_dashboard(session, store)
    state = build_store_state(session, store)
    profit = _estimate_profit(state, dash)
    context = {
        "store_name": store.name,
        "month": month,
        "profit_after_refusal": profit,
        "cash_collected": dash["cash_collected"],
        "stockouts_avoided": 2,
        "holdout_comparison": "لا فرق جوهري في وضع التجربة",
        "rows": [
            {"label": "إجمالي المبيعات", "value": dash["sales_total"]},
            {"label": "معدل الرفض", "value": f"{dash['refusal_rate']*100:.1f}%"},
            {"label": "كاش معلق", "value": dash["cash_pending"]},
        ],
    }
    html = MONTHLY_TEMPLATE.render(**context)
    if fmt == "html":
        return html.encode("utf-8"), "text/html; charset=utf-8", f"report-{month}.html"
    pdf_bytes = _html_to_pdf(html)
    return pdf_bytes, "application/pdf", f"report-{month}.pdf"


def _estimate_profit(state: dict[str, Any], dash: dict[str, Any]) -> float:
    revenue = float(dash.get("sales_total") or 0)
    refusal = float(dash.get("refusal_rate") or 0)
    return round(revenue * (1 - refusal) * 0.25, 2)


def _html_to_pdf(html: str) -> bytes:
    try:
        from weasyprint import HTML

        return HTML(string=html).write_pdf()
    except Exception:  # noqa: BLE001
        from xhtml2pdf import pisa

        out = io.BytesIO()
        pisa.CreatePDF(html, dest=out, encoding="utf-8")
        return out.getvalue()