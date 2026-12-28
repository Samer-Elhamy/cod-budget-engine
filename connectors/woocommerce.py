from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlparse

import httpx

from connectors.csv_sheets import CsvSheetsAdapter
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


def _validate_store_url(raw: str) -> tuple[str, str]:
    parsed = urlparse(raw.rstrip("/"))
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("store_url غير صالح.")
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    ):
        raise ValueError("يجب استخدام HTTPS في اتصال WooCommerce لحماية مفاتيح المتجر.")
    try:
        address = ipaddress.ip_address(parsed.hostname)
        if parsed.hostname not in {"127.0.0.1", "::1"} and not address.is_global:
            raise ValueError("عنوان WooCommerce لا يجوز أن يكون عنوان IP خاصًا أو داخليًا.")
    except ValueError as exc:
        if "does not appear to be an IPv4 or IPv6 address" not in str(exc):
            raise
    return raw.rstrip("/"), parsed.netloc.casefold()


class WooCommerceAdapter(StoreAdapter):
    """WooCommerce REST v3 reader with Link-header pagination."""

    name = "woocommerce"
    MAX_PAGES = 100

    def __init__(self) -> None:
        self._csv = CsvSheetsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        base, expected_host = _validate_store_url(str(credentials["store_url"]))
        api_base = f"{base}/wp-json/wc/v3"
        bundle = CanonicalBundle(meta={"source": "woocommerce", "pagination": "link_header"})
        visited: set[str] = set()
        expected_pages = 1

        with httpx.Client(
            timeout=60.0,
            auth=(credentials["consumer_key"], credentials["consumer_secret"]),
            follow_redirects=False,
        ) as client:
            next_url: str | None = f"{api_base}/orders"
            params: dict[str, Any] | None = {"per_page": 100, "orderby": "date", "order": "asc"}
            while next_url and len(visited) < self.MAX_PAGES:
                if next_url in visited:
                    raise ValueError("WooCommerce أرجع رابط صفحة مكررًا؛ أوقفت المزامنة.")
                parsed = urlparse(next_url)
                if parsed.netloc.casefold() != expected_host or parsed.scheme != urlparse(base).scheme:
                    raise ValueError("رابط ترقيم صفحات WooCommerce خرج عن نطاق المتجر.")
                visited.add(next_url)
                response = client.get(next_url, params=params)
                params = None
                if response.is_redirect:
                    raise ValueError("WooCommerce أعاد تحويلًا غير متوقعًا؛ لم يتم إرسال بيانات الاعتماد إلى وجهة أخرى.")
                response.raise_for_status()
                orders = response.json()
                if not isinstance(orders, list):
                    raise ValueError("استجابة WooCommerce غير متوقعة؛ كان متوقعًا قائمة طلبات.")
                try:
                    expected_pages = max(expected_pages, int(response.headers.get("X-WP-TotalPages", "1")))
                except ValueError:
                    pass
                for order in orders:
                    oid = str(order.get("id") or "").strip()
                    if not oid:
                        raise ValueError("WooCommerce أرجع طلبًا بدون ID.")
                    bundle.orders.append(scrub_bundle({
                        "id": oid,
                        "order_date": str(order.get("date_created") or "")[:10],
                        "total": float(order.get("total") or 0),
                        "status": _order_status(order.get("status")),
                    }))
                    for line in order.get("line_items") or []:
                        quantity = int(line.get("quantity") or 0)
                        bundle.order_items.append(scrub_bundle({
                            "order_id": oid,
                            "line_item_id": str(line.get("id") or ""),
                            "product_id": str(line.get("product_id") or ""),
                            "size": _line_size(line),
                            "quantity": quantity,
                            "line_total": float(line.get("total") or 0),
                        }))
                link = response.links.get("next") if hasattr(response, "links") else None
                next_url = link.get("url") if isinstance(link, dict) else None
                if not next_url and len(visited) < expected_pages:
                    bundle.meta["truncated"] = True
                    bundle.meta["limitations"] = "X-WP-TotalPages indicates additional pages but no next Link header was returned."
                    break
        if next_url:
            bundle.meta["truncated"] = True
            bundle.meta["limitations"] = "Pagination stopped at MAX_PAGES safety limit."
        bundle.meta["pages_fetched"] = len(visited)
        bundle.meta["expected_pages"] = expected_pages
        return bundle

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        return self._csv.parse_upload(content, filename, kind)


def _line_size(line: dict[str, Any]) -> str:
    for item in line.get("meta_data") or []:
        key = str(item.get("key") or "").strip().casefold()
        if key in {"size", "pa_size", "attribute_size", "مقاس", "المقاس"} and item.get("value") not in (None, ""):
            return str(item["value"]).strip()
    return "unknown"


def _order_status(raw: Any) -> str:
    value = str(raw or "").strip().casefold()
    if value in {"completed", "wc-completed"}:
        return "delivered"
    if value in {"refunded", "wc-refunded"}:
        return "returned"
    if value in {"cancelled", "canceled", "failed", "wc-cancelled", "wc-failed"}:
        return "cancelled"
    return value or "unknown"
