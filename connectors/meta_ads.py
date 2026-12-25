from __future__ import annotations

from typing import Any

from connectors.csv_io import read_table, require_columns
from connectors.csv_sheets import CsvSheetsAdapter
from connectors.store_adapter import CanonicalBundle, StoreAdapter


class MetaAdsAdapter(StoreAdapter):
    name = "meta"

    def __init__(self) -> None:
        self._csv = CsvSheetsAdapter()

    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        if credentials.get("use_marketing_api"):
            # TODO: Meta Marketing API client — disabled by default until App Review.
            raise NotImplementedError("Marketing API معطّل افتراضيًا؛ استخدم تصدير Ads Manager CSV")
        raise ValueError("وفّر ملف meta_report عبر الرفع أو sheet_csv_url")

    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        headers, rows = read_table(content, filename)
        aliases = {
            "campaign name": "ad_set_name",
            "ad set name": "ad_set_name",
            "amount spent (egp)": "spend",
            "day": "date",
        }
        norm_rows = []
        for row in rows:
            norm = {aliases.get(k.lower(), k): v for k, v in row.items()}
            norm_rows.append(norm)
        errors = require_columns(list(norm_rows[0].keys()) if norm_rows else headers, ["ad_set_name", "date", "spend"])
        bundle = CanonicalBundle(meta={"source": "meta_export", "errors": errors})
        if errors:
            return bundle
        for row in norm_rows:
            bundle.ad_spend.append(
                {
                    "ad_set_id": row.get("ad_set_name"),
                    "ad_set_name": row.get("ad_set_name"),
                    "date": row.get("date"),
                    "spend": float(str(row.get("spend", "0")).replace(",", "") or 0),
                    "content_ids": [],
                }
            )
        return bundle