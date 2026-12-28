from __future__ import annotations

import math
from typing import Any

from connectors.csv_io import read_table
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class GoogleAdsCsvAdapter(StoreAdapter):
    name = "google"

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        raise ValueError("ارفع تقرير Google Ads كـ CSV عبر uploads/google_ads")

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        _, rows = read_table(content, filename)
        bundle = CanonicalBundle(meta={"source": "google_ads_csv"})
        if not rows:
            bundle.meta["errors"] = [{
                "message_ar": "ملف Google Ads لا يحتوي على صفوف.",
                "column": "rows",
                "row": None,
                "location": "ملف",
            }]
            return bundle
        for index, row in enumerate(rows, start=1):
            ad_set = row.get("Ad group") or row.get("Campaign") or row.get("ad_set_name")
            spend = row.get("Cost") or row.get("spend")
            day = row.get("Day") or row.get("date")
            if not ad_set:
                bundle.meta.setdefault("errors", []).append({
                    "message_ar": "اسم الحملة أو المجموعة الإعلانية مطلوب.",
                    "column": "Ad group",
                    "row": index,
                    "location": "صف",
                })
                continue
            bundle.ad_spend.append(scrub_bundle({
                "platform": "google",
                "ad_set_id": ad_set,
                "ad_set_name": ad_set,
                "campaign_id": row.get("Campaign ID") or "",
                "date": day,
                "spend": _number(spend),
                "impressions": _integer(_number(row.get("Impr.") or row.get("Impressions") or 0)),
                "clicks": _integer(_number(row.get("Clicks") or 0)),
                "content_ids": [],
            }))
        return bundle


def _number(value: Any) -> float:
    try:
        return float(str(value or "0").replace(",", "") or 0)
    except (TypeError, ValueError):
        return math.nan


def _integer(value: float) -> int:
    return int(value) if math.isfinite(value) and value >= 0 and value.is_integer() else -1
