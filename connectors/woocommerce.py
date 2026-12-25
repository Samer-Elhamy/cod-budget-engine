from __future__ import annotations

from typing import Any

import httpx

from connectors.csv_sheets import CsvSheetsAdapter
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class WooCommerceAdapter(StoreAdapter):
    name = "woocommerce"

    def __init__(self) -> None:
        self._csv = CsvSheetsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        base = credentials["store_url"].rstrip("/")
        key = credentials["consumer_key"]
        secret = credentials["consumer_secret"]
        bundle = CanonicalBundle(meta={"source": "woocommerce"})
        with httpx.Client(base_url=f"{base}/wp-json/wc/v3", timeout=60.0) as client:
            orders_resp = client.get(
                "/orders",
                params={"per_page": 100},
                auth=(key, secret),
            )
            orders_resp.raise_for_status()
            for order in orders_resp.json():
                oid = str(order["id"])
                bundle.orders.append(
                    scrub_bundle(
                        {
                            "id": oid,
                            "order_date": order.get("date_created", "")[:10],
                            "total": float(order.get("total") or 0),
                        }
                    )
                )
                for line in order.get("line_items") or []:
                    bundle.order_items.append(
                        scrub_bundle(
                            {
                                "order_id": oid,
                                "product_id": str(line.get("product_id")),
                                "size": line.get("sku") or "M",
                                "quantity": int(line.get("quantity") or 1),
                            }
                        )
                    )
        return bundle

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        return self._csv.parse_upload(content, filename, kind)