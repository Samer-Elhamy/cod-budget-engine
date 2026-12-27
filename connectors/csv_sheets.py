from __future__ import annotations

from typing import Any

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


class CsvSheetsAdapter(StoreAdapter):
    name = "csv_sheets"

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        url = credentials.get("sheet_csv_url")
        if not url:
            raise ValueError("sheet_csv_url مطلوب لجلب Google Sheets كـ CSV عام")
        response = httpx.get(url, timeout=30.0)
        response.raise_for_status()
        return self.parse_upload(response.content, "sheet.csv", credentials.get("kind", "orders"))

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        headers, rows = read_table(content, filename)
        errors = require_columns(headers, _required_for_kind(kind))
        if kind in {"ad_spend", "meta_report", "tiktok_report"} and not ({"ad_set_id", "ad_set_name"} & set(headers)):
            errors.append({
                "message_ar": "يجب توفير عمود ad_set_id أو ad_set_name",
                "column": "ad_set_id", "row": None, "location": "عمود",
            })
        bundle = CanonicalBundle(meta={"kind": kind, "rows": len(rows), "errors": errors})
        if errors:
            return bundle

        if kind == "orders":
            grouped: dict[str, dict[str, Any]] = {}
            for row in rows:
                order_id = row["order_id"]
                order = grouped.setdefault(order_id, {
                    "id": order_id,
                    "order_date": row["order_date"],
                    "total": _number(row.get("total")),
                    "cash_collected": _optional_number(row.get("cash_collected")),
                    "ad_set_id": row.get("ad_set_id") or None,
                    "utm_campaign": row.get("utm_campaign") or None,
                })
                for field in ("ad_set_id", "utm_campaign", "order_date"):
                    if not order.get(field) and row.get(field):
                        order[field] = row[field]
                bundle.order_items.append(scrub_bundle({
                    "order_id": order_id,
                    "product_id": row["product_id"],
                    "size": row["size"],
                    "quantity": int(float(row.get("quantity") or 1)),
                    "line_total": _number(row.get("line_total")),
                }))
            bundle.orders = [scrub_bundle(order) for order in grouped.values()]

        elif kind == "inventory":
            for row in rows:
                bundle.inventory.append(scrub_bundle({
                    "product_id": row["product_id"], "size": row["size"],
                    "quantity": int(float(row.get("quantity") or 0)),
                }))

        elif kind == "products":
            for row in rows:
                bundle.products.append(scrub_bundle({
                    "id": row["product_id"],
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

        elif kind in ("ad_spend", "meta_report", "tiktok_report"):
            for row in rows:
                ad_set_id = row.get("ad_set_id") or row.get("ad_set_name")
                bundle.ad_spend.append(scrub_bundle({
                    "ad_set_id": ad_set_id,
                    "ad_set_name": row.get("ad_set_name") or ad_set_id,
                    "campaign_id": row.get("campaign_id") or None,
                    "date": row.get("date"),
                    "spend": _number(row.get("spend")),
                    "impressions": int(_number(row.get("impressions"))),
                    "clicks": int(_number(row.get("clicks"))),
                    "content_ids": _split_values(row.get("content_ids") or ""),
                }))

        elif kind == "shipments":
            for row in rows:
                bundle.shipments.append(scrub_bundle({
                    "shipment_id": row["shipment_id"],
                    "order_id": row["order_id"],
                    "status": row["status"],
                    "delivered_at": row.get("delivered_at"),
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
        "shipments": SHIP_COLS,
    }.get(kind, ORDERS_COLS)


def _number(raw: Any) -> float:
    return float(str(raw or "0").strip().replace(",", "") or 0)


def _optional_number(raw: Any) -> float | None:
    return None if raw in (None, "") else _number(raw)


def _split_values(raw: str) -> list[str]:
    return [part.strip() for part in raw.replace("|", ",").split(",") if part.strip()]


def _split_floats(raw: str) -> list[float]:
    return [_number(part) for part in raw.replace("|", ",").split(",") if part.strip()]
