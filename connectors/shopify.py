from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from connectors.csv_sheets import CsvSheetsAdapter
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class ShopifyAdapter(StoreAdapter):
    """Shopify REST compatibility connector.

    Shopify classifies REST Admin API as legacy. The API version is configurable
    and defaults to the latest stable version documented at implementation time.
    New integrations should migrate to GraphQL Admin API.
    """

    name = "shopify"
    DEFAULT_API_VERSION = "2026-10"
    MAX_PAGES = 100

    def __init__(self) -> None:
        self._csv = CsvSheetsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        shop = str(credentials["shop_domain"]).strip()
        token = credentials["access_token"]
        version = str(credentials.get("api_version") or self.DEFAULT_API_VERSION)
        shop_host = shop.removeprefix("https://").removeprefix("http://").strip("/")
        if not shop_host.endswith(".myshopify.com") or "/" in shop_host or ":" in shop_host:
            raise ValueError("shop_domain يجب أن يكون نطاق متجر *.myshopify.com فقط.")
        first_url = f"https://{shop_host}/admin/api/{version}/orders.json"
        headers = {"X-Shopify-Access-Token": token}
        bundle = CanonicalBundle(meta={
            "source": "shopify",
            "api": "REST Admin API (legacy)",
            "api_version_requested": version,
            "pagination": "link_header",
            "limitations": "Shopify REST Admin API is legacy; migrate new integrations to GraphQL.",
        })
        visited: set[str] = set()
        with httpx.Client(timeout=60.0, headers=headers, follow_redirects=False) as client:
            next_url: str | None = first_url
            params: dict[str, Any] | None = {
                "status": "any",
                "limit": 250,
                "order": "created_at asc",
            }
            while next_url and len(visited) < self.MAX_PAGES:
                if next_url in visited:
                    raise ValueError("Shopify أرجع رابط صفحة مكررًا؛ أوقفت المزامنة.")
                parsed = urlparse(next_url)
                if parsed.scheme != "https" or parsed.netloc != shop_host:
                    raise ValueError("رابط ترقيم صفحات Shopify خرج عن نطاق المتجر؛ تم إيقاف المزامنة.")
                visited.add(next_url)
                response = client.get(next_url, params=params)
                params = None
                response.raise_for_status()
                served_version = response.headers.get("X-Shopify-API-Version")
                if served_version:
                    bundle.meta["api_version_used"] = served_version
                    if served_version != version:
                        bundle.meta["api_version_fallback_detected"] = True
                orders = response.json().get("orders")
                if not isinstance(orders, list):
                    raise ValueError("استجابة Shopify لا تحتوي على orders list.")
                for order in orders:
                    oid = str(order.get("id") or "").strip()
                    if not oid:
                        raise ValueError("Shopify أرجع طلبًا بدون ID.")
                    created = str(order.get("created_at") or "")
                    bundle.orders.append(scrub_bundle({
                        "id": oid,
                        "order_date": created[:10],
                        "total": float(order.get("total_price") or 0),
                        "status": _order_status(order.get("fulfillment_status"), order.get("cancelled_at")),
                        "utm_campaign": _utm_campaign(order),
                    }))
                    for line in order.get("line_items") or []:
                        quantity = int(line.get("quantity") or 1)
                        unit_price = float(line.get("price") or 0)
                        bundle.order_items.append(scrub_bundle({
                            "order_id": oid,
                            "product_id": str(line.get("product_id") or ""),
                            "size": _line_size(line),
                            "quantity": quantity,
                            "line_total": unit_price * quantity,
                        }))
                link = response.links.get("next") if hasattr(response, "links") else None
                next_url = link.get("url") if isinstance(link, dict) else None
                if not next_url and len(orders) >= 250:
                    bundle.meta["truncated"] = True
                    bundle.meta["limitations"] = "Shopify returned a full page but did not provide a next Link header."
                    break
        if next_url:
            bundle.meta["truncated"] = True
            bundle.meta["limitations"] = "Pagination stopped at MAX_PAGES safety limit."
        bundle.meta["pages_fetched"] = len(visited)
        return bundle

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        return self._csv.parse_upload(content, filename, kind)


def _line_size(line: dict[str, Any]) -> str:
    properties = line.get("properties") or []
    for item in properties:
        name = str(item.get("name") or "").strip().casefold()
        if name in {"size", "pa_size", "مقاس", "المقاس"} and item.get("value") not in (None, ""):
            return str(item["value"]).strip()
    variant = str(line.get("variant_title") or "").strip()
    return variant if variant and variant.casefold() not in {"default title", "default"} else "unknown"


def _utm_campaign(order: dict[str, Any]) -> str | None:
    for attr in order.get("note_attributes") or []:
        if str(attr.get("name") or "").strip().casefold() in {"utm_campaign", "campaign"}:
            return str(attr.get("value") or "") or None
    return None



def _order_status(fulfillment_status: Any, cancelled_at: Any = None) -> str:
    if cancelled_at:
        return "cancelled"
    value = str(fulfillment_status or "").strip().casefold()
    if value == "fulfilled":
        return "delivered"
    if value == "partial":
        return "in_transit"
    return value or "unknown"
