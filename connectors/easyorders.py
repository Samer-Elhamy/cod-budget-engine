from __future__ import annotations

from typing import Any

import httpx

from connectors.csv_sheets import CsvSheetsAdapter
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class EasyOrdersAdapter(StoreAdapter):
    """EasyOrders Partner Apps API reader using its documented cursor contract."""

    name = "easyorders"
    API_URL = "https://api.easy-orders.net/api/partners-apps/v1/orders"
    PAGE_SIZE = 50
    MAX_PAGES = 10  # vendor documents a maximum of 500 recent orders per list call

    def __init__(self) -> None:
        self._csv = CsvSheetsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        access_token = credentials.get("access_token") or credentials.get("api_key")
        if not access_token:
            raise ValueError("EasyOrders يحتاج access_token صادرًا من OAuth Partner Apps.")
        base_url = str(credentials.get("api_base") or self.API_URL).rstrip("/")
        if base_url != self.API_URL:
            raise ValueError("EasyOrders API endpoint غير قابل للتغيير؛ استخدم endpoint الرسمي.")
        bundle = CanonicalBundle(meta={
            "source": "easyorders_partner_apps",
            "pagination": "cursor",
            "limitations": "Vendor endpoint returns at most 500 orders from the last 14 days. Token refresh is not managed by this connector.",
            "history_window_days": 14,
            "max_records": 500,
        })
        cursor: str | None = None
        seen_cursors: set[str] = set()
        with httpx.Client(timeout=45.0, headers={"Authorization": f"Bearer {access_token}"}) as client:
            for _ in range(self.MAX_PAGES):
                params: list[tuple[str, str]] = [
                    ("limit", str(self.PAGE_SIZE)),
                    ("join", "items"),
                    ("sort", "created_at,ASC"),
                ]
                if cursor:
                    if cursor in seen_cursors:
                        raise ValueError("EasyOrders أرجع cursor مكررًا؛ أوقفت المزامنة.")
                    seen_cursors.add(cursor)
                    params.append(("cursor", cursor))
                response = client.get(base_url, params=params)
                response.raise_for_status()
                answer = response.json()
                rows = answer.get("data") if isinstance(answer, dict) else None
                if not isinstance(rows, list):
                    raise ValueError("استجابة EasyOrders لا تحتوي على data list.")
                for order in rows:
                    _append_order(bundle, order)
                next_cursor = answer.get("next_cursor")
                if not next_cursor:
                    cursor = None
                    break
                cursor = str(next_cursor)
            if cursor:
                bundle.meta["truncated"] = True
                bundle.meta["limitations"] += " Connector page safety limit reached."

        bundle.meta["pages_fetched"] = len(seen_cursors) + (1 if bundle.orders else 0)
        return bundle

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        return self._csv.parse_upload(content, filename, kind)


def _append_order(bundle: CanonicalBundle, order: dict[str, Any]) -> None:
    order_id = str(order.get("id") or "").strip()
    if not order_id:
        raise ValueError("EasyOrders أرجع طلبًا بدون ID.")
    items = order.get("items") or []
    quantities = [max(1, int(item.get("quantity") or 1)) for item in items]
    gross = sum(float(item.get("price") or 0) * qty for item, qty in zip(items, quantities))
    total = max(0.0, gross - float(order.get("coupon_discount") or 0))
    bundle.orders.append(scrub_bundle({
        "id": order_id,
        "order_date": str(order.get("created_at") or "")[:10],
        "total": total,
        "status": order.get("shipping_status") or order.get("status"),
        "utm_campaign": order.get("utm_campaign") or None,
        "ad_set_id": order.get("metadata", {}).get("ad_set_id") if isinstance(order.get("metadata"), dict) else None,
    }))
    for item, quantity in zip(items, quantities):
        metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        size = metadata.get("size") or metadata.get("variant_title") or "unknown"
        unit_price = float(item.get("price") or 0)
        bundle.order_items.append(scrub_bundle({
            "order_id": order_id,
            "product_id": str(item.get("product_id") or ""),
            "size": str(size),
            "quantity": quantity,
            "line_total": unit_price * quantity,
        }))
