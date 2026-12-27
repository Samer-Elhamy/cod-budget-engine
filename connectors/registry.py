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
    """Upsert normalized rows by stable identifiers so repeat imports are idempotent."""
    identities: dict[str, tuple[str, ...]] = {
        "orders": ("id",),
        "order_items": ("order_id", "product_id", "size"),
        "inventory": ("product_id", "size"),
        "ad_spend": ("ad_set_id", "date"),
        "shipments": ("shipment_id",),
        "products": ("id",),
    }
    for collection, identity_fields in identities.items():
        existing = list(target.get(collection) or [])
        positions = {
            tuple(str(row.get(field) or "") for field in identity_fields): index
            for index, row in enumerate(existing)
            if all(row.get(field) not in (None, "") for field in identity_fields)
        }
        for incoming in bundle_dict.get(collection) or []:
            identity = tuple(str(incoming.get(field) or "") for field in identity_fields)
            if all(identity) and identity in positions:
                existing[positions[identity]] = incoming
            else:
                if all(identity):
                    positions[identity] = len(existing)
                existing.append(incoming)
        target[collection] = existing
    target.setdefault("meta", {}).update(bundle_dict.get("meta") or {})
    return target
