from __future__ import annotations

from typing import Any

import httpx

from connectors.csv_io import read_table, require_columns
from connectors.csv_sheets import CsvSheetsAdapter
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class BostaAdapter(StoreAdapter):
    name = "bosta"

    def __init__(self) -> None:
        self._csv = CsvSheetsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        api_key = credentials["api_key"]
        bundle = CanonicalBundle(meta={
            "source": "bosta_api",
            "limitations": "Direct sync currently accepts one API response page only. A full CSV export is required when the response reaches the configured page limit.",
        })
        resp = httpx.get(
            "https://app.bosta.co/api/v2/deliveries",
            headers={"Authorization": api_key},
            params={"limit": 100},
            timeout=60.0,
        )
        resp.raise_for_status()
        payload = resp.json()
        rows = payload.get("data") or payload.get("deliveries") or []
        if not isinstance(rows, list):
            raise ValueError("استجابة Bosta غير متوقعة؛ كان متوقعًا data list.")
        for row in rows:
            shipment_id = str(row.get("_id") or row.get("id") or "").strip()
            order_id = str(row.get("businessReference") or row.get("order_id") or "").strip()
            bundle.shipments.append(scrub_bundle({
                "shipment_id": shipment_id,
                "order_id": order_id,
                "status": _map_status(row.get("state")),
                "delivered_at": row.get("deliveredAt"),
                "updated_at": row.get("updatedAt") or row.get("updated_at"),
            }))
        if len(rows) >= 100:
            bundle.meta["truncated"] = True
            bundle.meta["limitations"] += " Response contains 100 rows; pagination completeness is not proven."
        bundle.meta["rows_fetched"] = len(rows)
        return bundle

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        if kind != "shipments":
            return self._csv.parse_upload(content, filename, kind)
        headers, rows = read_table(content, filename)
        errors = require_columns(headers, ["tracking_number", "order_id", "state"])
        bundle = CanonicalBundle(meta={"source": "bosta_csv", "errors": errors})
        if errors:
            return bundle
        for row in rows:
            bundle.shipments.append(scrub_bundle({
                "shipment_id": row.get("tracking_number"),
                "order_id": row["order_id"],
                "status": _map_status(row.get("state")),
                "delivered_at": row.get("delivery_date"),
                "updated_at": row.get("updated_at"),
            }))
        return bundle


def _map_status(raw: Any) -> str:
    value = str(raw or "").strip().casefold()
    if any(token in value for token in ("deliver", "تم التسليم")):
        return "delivered"
    if any(token in value for token in ("refus", "رفض")):
        return "refused"
    if any(token in value for token in ("return", "مرتج")):
        return "returned"
    return value or "unknown"
