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


def _identity(collection: str, row: dict[str, Any]) -> tuple[str, ...] | None:
    if collection == "order_items":
        if row.get("line_item_id") not in (None, ""):
            return (str(row.get("order_id") or ""), "line", str(row["line_item_id"]))
        fields = ("order_id", "product_id", "size")
    elif collection == "ad_spend":
        fields = ("platform", "ad_set_id", "date", "campaign_id")
    else:
        fields = {
            "orders": ("id",),
            "inventory": ("product_id", "size"),
            "shipments": ("shipment_id",),
            "products": ("id",),
        }[collection]
    values = tuple(str(row.get(field) or "") for field in fields)
    required = values[:-1] if collection == "ad_spend" else values
    return values if all(required) else None


def _aggregate_incoming(collection: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if collection not in {"ad_spend", "inventory"}:
        return rows
    grouped: dict[tuple[str, ...], dict[str, Any]] = {}
    output: list[dict[str, Any]] = []
    for row in rows:
        key = _identity(collection, row)
        if key is None:
            output.append(row)
            continue
        if key not in grouped:
            grouped[key] = dict(row)
            continue
        current = grouped[key]
        if collection == "inventory":
            current["quantity"] = float(current.get("quantity") or 0) + float(row.get("quantity") or 0)
        else:
            for field in ("spend", "impressions", "clicks"):
                current[field] = float(current.get(field) or 0) + float(row.get(field) or 0)
            current["content_ids"] = sorted(set(current.get("content_ids") or []) | set(row.get("content_ids") or []))
    output.extend(grouped.values())
    return output


def merge_bundles(target: dict[str, Any], bundle_dict: dict[str, Any]) -> dict[str, Any]:
    """Idempotently upsert canonical rows by stable source identifiers."""
    collections = ("orders", "order_items", "inventory", "ad_spend", "shipments", "products")
    for collection in collections:
        existing = list(target.get(collection) or [])
        positions = {
            key: index
            for index, row in enumerate(existing)
            if (key := _identity(collection, row)) is not None
        }
        incoming = _aggregate_incoming(collection, list(bundle_dict.get(collection) or []))
        for row in incoming:
            key = _identity(collection, row)
            if key is not None and key in positions:
                existing[positions[key]] = row
            else:
                if key is not None:
                    positions[key] = len(existing)
                existing.append(row)
        target[collection] = existing
    target.setdefault("meta", {}).update(bundle_dict.get("meta") or {})
    return target
