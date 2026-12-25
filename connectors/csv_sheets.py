from __future__ import annotations

from typing import Any

import httpx

from connectors.csv_io import read_table, require_columns
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


ORDERS_COLS = ["order_id", "order_date", "product_id", "size", "quantity", "total"]
INV_COLS = ["product_id", "size", "quantity"]
AD_COLS = ["ad_set_name", "date", "spend"]
SHIP_COLS = ["shipment_id", "order_id", "status", "delivered_at"]


class CsvSheetsAdapter(StoreAdapter):
    name = "csv_sheets"

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        url = credentials.get("sheet_csv_url")
        if not url:
            raise ValueError("sheet_csv_url مطلوب لجلب Google Sheets كـ CSV عام")
        resp = httpx.get(url, timeout=30.0)
        resp.raise_for_status()
        kind = credentials.get("kind", "orders")
        return self.parse_upload(resp.content, "sheet.csv", kind)

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        headers, rows = read_table(content, filename)
        errors = require_columns(headers, _required_for_kind(kind))
        bundle = CanonicalBundle(meta={"kind": kind, "rows": len(rows), "errors": errors})
        if errors:
            return bundle

        if kind == "orders":
            for i, row in enumerate(rows, start=2):
                order_row: dict[str, Any] = {
                    "id": row["order_id"],
                    "order_date": row["order_date"],
                    "product_id": row["product_id"],
                    "total": float(row.get("total") or 0),
                }
                for pii_key in ("customer_phone", "customer_name", "note", "shipping_address"):
                    if row.get(pii_key):
                        order_row[pii_key] = row[pii_key]
                bundle.orders.append(scrub_bundle(order_row))
                bundle.order_items.append(
                    scrub_bundle(
                        {
                            "order_id": row["order_id"],
                            "product_id": row["product_id"],
                            "size": row["size"],
                            "quantity": int(float(row.get("quantity") or 1)),
                        }
                    )
                )
        elif kind == "inventory":
            for row in rows:
                bundle.inventory.append(
                    scrub_bundle(
                        {
                            "product_id": row["product_id"],
                            "size": row["size"],
                            "quantity": int(float(row.get("quantity") or 0)),
                        }
                    )
                )
        elif kind in ("ad_spend", "meta_report", "tiktok_report"):
            for row in rows:
                bundle.ad_spend.append(
                    scrub_bundle(
                        {
                            "ad_set_id": row.get("ad_set_id") or row.get("ad_set_name"),
                            "ad_set_name": row.get("ad_set_name") or row.get("ad_set_id"),
                            "date": row.get("date"),
                            "spend": float(row.get("spend") or 0),
                            "content_ids": _split_ids(row.get("content_ids")),
                        }
                    )
                )
        elif kind == "shipments":
            for row in rows:
                bundle.shipments.append(
                    scrub_bundle(
                        {
                            "shipment_id": row["shipment_id"],
                            "order_id": row["order_id"],
                            "status": row["status"],
                            "delivered_at": row.get("delivered_at"),
                        }
                    )
                )
        return bundle


def _required_for_kind(kind: str) -> list[str]:
    return {
        "orders": ORDERS_COLS,
        "inventory": INV_COLS,
        "ad_spend": AD_COLS,
        "meta_report": AD_COLS,
        "tiktok_report": AD_COLS,
        "shipments": SHIP_COLS,
    }.get(kind, ORDERS_COLS)


def _split_ids(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [p.strip() for p in raw.replace("|", ",").split(",") if p.strip()]