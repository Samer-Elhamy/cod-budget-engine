from __future__ import annotations

from typing import Any

from connectors.meta_ads import MetaAdsAdapter
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class TikTokCsvAdapter(StoreAdapter):
    name = "tiktok_csv"

    def __init__(self) -> None:
        self._csv = MetaAdsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        raise ValueError("ارفع تقرير TikTok CSV؛ المزامنة المباشرة غير متاحة لهذا الموصل.")

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        bundle = self._csv.parse_upload(content, filename, kind)
        bundle.meta["source"] = "tiktok_csv"
        for row in bundle.ad_spend:
            row["platform"] = "tiktok"
        return bundle
