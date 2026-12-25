from __future__ import annotations

from typing import Any

from connectors.meta_ads import MetaAdsAdapter
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class TikTokCsvAdapter(StoreAdapter):
    name = "tiktok_csv"

    def __init__(self) -> None:
        self._meta_style = MetaAdsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        raise ValueError("ارفع tiktok_report CSV")

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        bundle = self._meta_style.parse_upload(content, filename, kind)
        bundle.meta["source"] = "tiktok_csv"
        return bundle