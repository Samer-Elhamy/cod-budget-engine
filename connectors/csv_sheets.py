from __future__ import annotations

import math
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from connectors.csv_io import read_table, require_columns
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter

ORDERS_COLS = ["order_id", "order_date", "product_id", "size", "quantity", "total"]
INV_COLS = ["product_id", "size", "quantity"]
AD_COLS = ["date", "spend"]
SHIP_COLS = ["shipment_id", "order_id", "status", "delivered_at"]
PRODUCT_COLS = [
    "product_id", "product_name", "category", "price", "unit_cost",
    "ship_cost", "refusal_cost", "cod_fee_rate", "core_sizes", "stale_value",
]


def _is_google_host(host: str) -> bool:
    host = host.casefold().rstrip(".")
    return (
        host in {"docs.google.com", "drive.google.com", "sheets.googleapis.com"}
        or host.endswith(".googleusercontent.com")
    )


class CsvSheetsAdapter(StoreAdapter):
    name = "csv_sheets"

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        url = str(credentials.get("sheet_csv_url") or "").strip()
        if not url:
            raise ValueError("sheet_csv_url مطلوب لجلب Google Sheets كـ CSV عام")
        current = url
        for _ in range(4):
            parsed = urlparse(current)
            if parsed.scheme != "https" or not parsed.hostname or not _is_google_host(parsed.hostname):
                raise ValueError("رابط Google Sheets يجب أن يستخدم HTTPS ونطاق Google موثوقًا.")
            with httpx.Client(timeout=30.0, follow_redirects=False) as client:
                response = client.get(current)
            if not response.is_redirect:
                response.raise_for_status()
                return self.parse_upload(
                    response.content,
                    "sheet.csv",
                    str(credentials.get("kind") or "orders"),
                )
            location = response.headers.get("location")
            if not location:
                raise ValueError("Google Sheets أعاد تحويلًا بدون عنوان وجهة.")
            current = urljoin(current, location)
        raise ValueError("تجاوز رابط Google Sheets عدد التحويلات المسموح.")


    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        headers, rows = read_table(content, filename)
        errors = require_columns(headers, _required_for_kind(kind))
        if not rows:
            errors.append({
                "message_ar": "الملف لا يحتوي على أي صفوف بيانات.",
                "column": "rows", "row": None, "location": "ملف",
            })
        if kind in {"ad_spend", "meta_report", "tiktok_report", "google_ads"} and not ({"ad_set_id", "ad_set_name"} & set(headers)):
            errors.append({
                "message_ar": "يجب توفير عمود ad_set_id أو ad_set_name",
                "column": "ad_set_id", "row": None, "location": "عمود",
            })
        bundle = CanonicalBundle(meta={"kind": kind, "rows": len(rows), "errors": errors})
        if errors:
            return bundle

        if kind == "orders":
            grouped: dict[str, dict[str, Any]] = {}
            line_items: dict[tuple[str, str, str], dict[str, Any]] = {}
            for row in rows:
                order_id = row.get("order_id", "").strip()
                order = grouped.setdefault(order_id, {
                    "id": order_id,
                    "order_date": row.get("order_date"),
                    "total": _number(row.get("total")),
                    "cash_collected": _optional_number(row.get("cash_collected")),
                    "ad_set_id": row.get("ad_set_id") or None,
                    "utm_campaign": row.get("utm_campaign") or None,
                    "status": row.get("status") or None,
                })
                for field in ("ad_set_id", "utm_campaign", "order_date", "status"):
                    if not order.get(field) and row.get(field):
                        order[field] = row[field]
                size = row.get("size", "").strip()
                key = (order_id, row.get("product_id", "").strip(), size)
                item = line_items.setdefault(key, {
                    "order_id": order_id,
                    "product_id": row.get("product_id", "").strip(),
                    "size": size,
                    "quantity": 0,
                    "line_total": 0.0,
                })
                item["quantity"] += _integer(row.get("quantity"))
                item["line_total"] += _number(row.get("line_total")) if row.get("line_total") not in (None, "") else 0.0
                if row.get("line_item_id"):
                    item["line_item_id"] = row.get("line_item_id")
            bundle.orders = [scrub_bundle(order) for order in grouped.values()]
            bundle.order_items = [scrub_bundle(item) for item in line_items.values()]

        elif kind == "inventory":
            for row in rows:
                bundle.inventory.append(scrub_bundle({
                    "product_id": row["product_id"].strip(),
                    "size": row["size"].strip(),
                    "quantity": _integer(row.get("quantity")),
                }))

        elif kind == "products":
            for row in rows:
                bundle.products.append(scrub_bundle({
                    "id": row["product_id"].strip(),
                    "name": row["product_name"],
                    "category": row["category"],
                    "price": _number(row["price"]),
                    "unit_cost": _number(row["unit_cost"]),
                    "ship_cost": _number(row["ship_cost"]),
                    "refusal_cost": _number(row["refusal_cost"]),
                    "cod_fee_rate": _number(row["cod_fee_rate"]),
                    "core_sizes": _split_values(row["core_sizes"]),
                    "stale_value": _number(row["stale_value"]),
                    "discount_options": _split_floats(row.get("discount_options") or "0,0.1,0.2,0.3"),
                }))

        elif kind in ("ad_spend", "meta_report", "tiktok_report", "google_ads"):
            platform = {"meta_report": "meta", "tiktok_report": "tiktok", "google_ads": "google"}.get(kind, "custom")
            for row in rows:
                ad_set_id = row.get("ad_set_id") or row.get("ad_set_name")
                bundle.ad_spend.append(scrub_bundle({
                    "platform": row.get("platform") or platform,
                    "ad_set_id": ad_set_id,
                    "ad_set_name": row.get("ad_set_name") or ad_set_id,
                    "campaign_id": row.get("campaign_id") or "",
                    "date": row.get("date"),
                    "spend": _number(row.get("spend")),
                    "impressions": _integer(_number(row.get("impressions") or 0)),
                    "clicks": _integer(_number(row.get("clicks") or 0)),
                    "content_ids": _split_values(row.get("content_ids") or ""),
                }))
        elif kind == "shipments":
            for row in rows:
                bundle.shipments.append(scrub_bundle({
                    "shipment_id": row["shipment_id"].strip(),
                    "order_id": row["order_id"].strip(),
                    "status": row["status"].strip(),
                    "delivered_at": row.get("delivered_at"),
                    "updated_at": row.get("updated_at"),
                }))
        return bundle


def _required_for_kind(kind: str) -> list[str]:
    return {
        "orders": ORDERS_COLS,
        "inventory": INV_COLS,
        "products": PRODUCT_COLS,
        "ad_spend": AD_COLS,
        "meta_report": AD_COLS,
        "tiktok_report": AD_COLS,
        "google_ads": AD_COLS,
        "shipments": SHIP_COLS,
    }.get(kind, ORDERS_COLS)


def _number(raw: Any) -> float:
    if raw in (None, ""):
        return math.nan
    try:
        return float(str(raw).strip().replace(",", ""))
    except (TypeError, ValueError):
        return math.nan


def _optional_number(raw: Any) -> float | None:
    return None if raw in (None, "") else _number(raw)


def _integer(raw: Any) -> int:
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return -1
    if not math.isfinite(number) or not number.is_integer():
        return -1
    return int(number)


def _split_values(raw: str) -> list[str]:
    return [part.strip() for part in raw.replace("|", ",").split(",") if part.strip()]


def _split_floats(raw: str) -> list[float]:
    return [_number(part) for part in raw.replace("|", ",").split(",") if part.strip()]
