from __future__ import annotations

from connectors.registry import merge_bundles


def test_merge_is_idempotent_for_orders_products_and_inventory() -> None:
    target = {}
    bundle = {
        "orders": [{"id": "o-1", "total": 100}],
        "products": [{"id": "p-1", "name": "shirt"}],
        "inventory": [{"product_id": "p-1", "size": "M", "quantity": 5}],
        "ad_spend": [{
            "platform": "meta",
            "ad_set_id": "ad-1",
            "date": "2026-12-20",
            "campaign_id": "c-1",
            "spend": 100,
            "impressions": 1000,
            "clicks": 20,
        }],
    }
    merge_bundles(target, bundle)
    merge_bundles(target, bundle)
    assert len(target["orders"]) == 1
    assert len(target["products"]) == 1
    assert len(target["inventory"]) == 1
    assert target["inventory"][0]["quantity"] == 5
    assert len(target["ad_spend"]) == 1
    assert target["ad_spend"][0]["spend"] == 100


def test_merge_aggregates_duplicate_rows_within_one_upload() -> None:
    target = {}
    merge_bundles(target, {
        "inventory": [
            {"product_id": "p-1", "size": "M", "quantity": 2},
            {"product_id": "p-1", "size": "M", "quantity": 3},
        ],
        "ad_spend": [
            {"platform": "meta", "ad_set_id": "ad-1", "date": "2026-12-20", "campaign_id": "c-1", "spend": 10, "impressions": 100, "clicks": 5},
            {"platform": "meta", "ad_set_id": "ad-1", "date": "2026-12-20", "campaign_id": "c-1", "spend": 15, "impressions": 200, "clicks": 8},
        ],
    })
    assert len(target["inventory"]) == 1
    assert target["inventory"][0]["quantity"] == 5
    assert len(target["ad_spend"]) == 1
    assert target["ad_spend"][0]["spend"] == 25
    assert target["ad_spend"][0]["impressions"] == 300


def test_ad_spend_from_different_platforms_does_not_merge() -> None:
    target = {}
    merge_bundles(target, {
        "ad_spend": [
            {"platform": "meta", "ad_set_id": "ad-1", "date": "2026-12-20", "campaign_id": "", "spend": 10},
            {"platform": "tiktok", "ad_set_id": "ad-1", "date": "2026-12-20", "campaign_id": "", "spend": 20},
        ],
    })
    assert len(target["ad_spend"]) == 2

# content-addressed object regenerated for branch commit
