from __future__ import annotations

from typing import Any

import httpx

from connectors.csv_sheets import CsvSheetsAdapter
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class EasyOrdersAdapter(StoreAdapter):
    """EasyOrders client — TODO: confirm official API paths with vendor docs."""

    name = "easyorders"

    def __init__(self) -> None:
        self._csv = CsvSheetsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        base = credentials.get("api_base", "https://api.easyorders.app/v1")
        api_key = credentials["api_key"]
        bundle = CanonicalBundle(meta={"source": "easyorders", "guessed_api": True})
        # Documented-guess endpoint; replace when OpenAPI is confirmed.
        resp = httpx.get(
            f"{base.rstrip('/')}/orders",
            headers={"Authorization": f"Bearer {api_key}"},
            params={"limit": 100},
            timeout=60.0,
        )
        if resp.status_code >= 400:
            raise ValueError(
                "فشل الاتصال بـ EasyOrders — استخدم تصدير CSV أو راجع مفتاح API (TODO: مسار رسمي)"
            )
        data = resp.json()
        items = data if isinstance(data, list) else data.get("data") or []
        for order in items:
            oid = str(order.get("id") or order.get("order_number"))
            bundle.orders.append(
                scrub_bundle(
                    {
                        "id": oid,
                        "order_date": str(order.get("created_at", ""))[:10],
                        "total": float(order.get("total") or order.get("amount") or 0),
                    }
                )
            )
        return bundle

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        return self._csv.parse_upload(content, filename, kind)