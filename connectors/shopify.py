from __future__ import annotations

from typing import Any

import httpx

from connectors.csv_sheets import CsvSheetsAdapter
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class ShopifyAdapter(StoreAdapter):
    name = "shopify"

    def __init__(self) -> None:
        self._csv = CsvSheetsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        shop = credentials["shop_domain"]
        token = credentials["access_token"]
        bundle = CanonicalBundle(meta={"source": "shopify"})
        url = f"https://{shop}/admin/api/2024-10/orders.json"
        headers = {"X-Shopify-Access-Token": token}
        resp = httpx.get(url, headers=headers, params={"status": "any", "limit": 100}, timeout=60.0)
        resp.raise_for_status()
        for order in resp.json().get("orders") or []:
            oid = str(order["id"])
            bundle.orders.append(
                scrub_bundle(
                    {
                        "id": oid,
                        "order_date": (order.get("created_at") or "")[:10],
                        "total": float(order.get("total_price") or 0),
                    }
                )
            )
            for line in order.get("line_items") or []:
                bundle.order_items.append(
                    scrub_bundle(
                        {
                            "order_id": oid,
                            "product_id": str(line.get("product_id")),
                            "size": line.get("variant_title") or "M",
                            "quantity": int(line.get("quantity") or 1),
                        }
                    )
                )
        return bundle

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        return self._csv.parse_upload(content, filename, kind)