from __future__ import annotations

from typing import Any

from connectors.csv_io import read_table
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class GoogleAdsCsvAdapter(StoreAdapter):
    name = "google"

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        raise ValueError("ارفع تقرير Google Ads كـ CSV عبر uploads/ad_spend")

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        headers, rows = read_table(content, filename)
        bundle = CanonicalBundle(meta={"source": "google_ads_csv"})
        for row in rows:
            ad_set = row.get("Ad group") or row.get("Campaign") or row.get("ad_set_name")
            spend = row.get("Cost") or row.get("spend")
            day = row.get("Day") or row.get("date")
            if not ad_set:
                continue
            bundle.ad_spend.append(
                {
                    "ad_set_id": ad_set,
                    "ad_set_name": ad_set,
                    "date": day,
                    "spend": float(str(spend or "0").replace(",", "") or 0),
                    "content_ids": [],
                }
            )
        return bundle