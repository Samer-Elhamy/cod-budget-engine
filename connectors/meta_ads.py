from __future__ import annotations

import math
from typing import Any

from connectors.csv_io import read_table
from connectors.privacy_boundary import scrub_bundle
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class MetaAdsAdapter(StoreAdapter):
    name = "meta"

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        if credentials.get("use_marketing_api"):
            raise NotImplementedError("Marketing API غير مفعّل؛ استخدم تصدير Ads Manager CSV.")
        raise ValueError("ارفع تقرير Meta CSV؛ المزامنة المباشرة غير متاحة لهذا الموصل.")

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        headers, rows = read_table(content, filename)
        aliases = {
            "ad set name": "ad_set_name",
            "ad set id": "ad_set_id",
            "ad set": "ad_set_name",
            "amount spent (egp)": "spend",
            "amount spent": "spend",
            "day": "date",
            "campaign id": "campaign_id",
            "campaign name": "campaign_name",
        }
        normalized: list[dict[str, str]] = []
        for row in rows:
            item = {
                aliases.get(key.strip().lower(), key.strip().lower().replace(" ", "_")): value
                for key, value in row.items()
            }
            if not item.get("ad_set_id") and item.get("ad_set_name"):
                item["ad_set_id"] = item["ad_set_name"]
            normalized.append(item)

        source_headers = {
            aliases.get(h.strip().lower(), h.strip().lower().replace(" ", "_"))
            for h in headers
        }
        missing = [field for field in ("date", "spend") if field not in source_headers]
        if not ({"ad_set_id", "ad_set_name"} & source_headers):
            missing.append("ad_set_name")
        errors: list[dict[str, Any]] = []
        if missing:
            errors.append({
                "message_ar": f"أعمدة تقرير Meta المطلوبة غير موجودة: {', '.join(missing)}",
                "column": missing[0],
                "row": None,
                "location": "عمود",
            })
        if not rows:
            errors.append({
                "message_ar": "ملف Meta لا يحتوي على صفوف.",
                "column": "rows",
                "row": None,
                "location": "ملف",
            })

        bundle = CanonicalBundle(meta={"source": "meta_export", "rows": len(rows), "errors": errors})
        if errors:
            return bundle
        for row in normalized:
            ad_set_id = row.get("ad_set_id") or row.get("ad_set_name")
            bundle.ad_spend.append(scrub_bundle({
                "platform": "meta",
                "ad_set_id": ad_set_id,
                "ad_set_name": row.get("ad_set_name") or ad_set_id,
                "campaign_id": row.get("campaign_id") or "",
                "campaign_name": row.get("campaign_name"),
                "date": row.get("date"),
                "spend": _number(row.get("spend")),
                "impressions": _integer(_number(row.get("impressions") or 0)),
                "clicks": _integer(_number(row.get("clicks") or 0)),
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
