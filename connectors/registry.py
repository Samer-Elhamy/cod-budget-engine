from __future__ import annotations

from typing import Any

from connectors.bosta import BostaAdapter
from connectors.csv_sheets import CsvSheetsAdapter
from connectors.easyorders import EasyOrdersAdapter
from connectors.google_ads import GoogleAdsCsvAdapter
from connectors.meta_ads import MetaAdsAdapter
from connectors.shopify import ShopifyAdapter
from connectors.store_adapter import StoreAdapter
from connectors.tiktok_csv import TikTokCsvAdapter
from connectors.woocommerce import WooCommerceAdapter

ADAPTERS: dict[str, type[StoreAdapter]] = {
    "csv_sheets": CsvSheetsAdapter,
    "woocommerce": WooCommerceAdapter,
    "easyorders": EasyOrdersAdapter,
    "shopify": ShopifyAdapter,
    "bosta": BostaAdapter,
    "meta": MetaAdsAdapter,
    "google": GoogleAdsCsvAdapter,
    "tiktok_csv": TikTokCsvAdapter,
}


def get_adapter(name: str) -> StoreAdapter:
    cls = ADAPTERS.get(name)
    if not cls:
        raise KeyError(f"موصل غير معروف: {name}")
    return cls()


def merge_bundles(target: dict[str, Any], bundle_dict: dict[str, Any]) -> dict[str, Any]:
    for key in ("orders", "order_items", "inventory", "ad_spend", "shipments", "products"):
        target.setdefault(key, [])
        target[key].extend(bundle_dict.get(key) or [])
    target.setdefault("meta", {}).update(bundle_dict.get("meta") or {})
    return target