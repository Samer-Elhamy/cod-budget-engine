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
        bundle = CanonicalBundle(meta={"source": "bosta_api"})
        resp = httpx.get(
            "https://app.bosta.co/api/v2/deliveries",
            headers={"Authorization": api_key},
            params={"limit": 100},
            timeout=60.0,
        )
        if resp.status_code >= 400:
            raise ValueError("فشل جلب شحنات Bosta — تحقق من مفتاح API أو ارفع CSV")
        payload = resp.json()
        rows = payload.get("data") or payload.get("deliveries") or []
        for row in rows:
            bundle.shipments.append(
                scrub_bundle(
                    {
                        "shipment_id": str(row.get("_id") or row.get("id")),
                        "order_id": str(row.get("businessReference") or row.get("order_id")),
                        "status": _map_status(row.get("state")),
                        "delivered_at": row.get("deliveredAt"),
                    }
                )
            )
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
            bundle.shipments.append(
                scrub_bundle(
                    {
                        "shipment_id": row.get("tracking_number"),
                        "order_id": row["order_id"],
                        "status": _map_status(row.get("state")),
                        "delivered_at": row.get("delivery_date"),
                    }
                )
            )
        return bundle


def _map_status(raw: Any) -> str:
    text = str(raw or "").lower()
    if "deliver" in text and "refus" not in text:
        return "delivered"
    if "refus" in text or "رفض" in text:
        return "refused"
    if "return" in text or "مرتج" in text:
        return "returned"
    return text or "unknown"