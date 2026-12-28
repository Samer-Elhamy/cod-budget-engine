from __future__ import annotations

import pytest

from connectors.bosta import _map_status
from connectors.csv_sheets import CsvSheetsAdapter
from connectors.google_ads import GoogleAdsCsvAdapter
from connectors.meta_ads import MetaAdsAdapter
from connectors.shopify import ShopifyAdapter
from connectors.tiktok_csv import TikTokCsvAdapter
from connectors.woocommerce import _validate_store_url


def test_meta_and_tiktok_spend_platforms_are_distinct() -> None:
    data = b"Ad set name,Day,Amount spent\nCampaign A,2026-12-20,100\n"
    meta = MetaAdsAdapter().parse_upload(data, "meta.csv", "meta_report")
    tiktok = TikTokCsvAdapter().parse_upload(data, "tiktok.csv", "tiktok_report")
    assert meta.ad_spend[0]["platform"] == "meta"
    assert tiktok.ad_spend[0]["platform"] == "tiktok"


def test_google_ads_spend_is_tagged_google() -> None:
    data = b"Ad group,Day,Cost\nGroup A,2026-12-20,120\n"
    bundle = GoogleAdsCsvAdapter().parse_upload(data, "google.csv", "google_ads")
    assert bundle.ad_spend[0]["platform"] == "google"


def test_bosta_does_not_classify_undelivered_as_delivered() -> None:
    assert _map_status("undelivered") == "in_transit"
    assert _map_status("Not delivered") == "in_transit"
    assert _map_status("Delivered") == "delivered"
    assert _map_status("Returned") == "returned"


def test_shopify_rejects_non_shopify_hosts_before_request() -> None:
    adapter = ShopifyAdapter()
    with pytest.raises(ValueError, match="myshopify.com"):
        adapter.fetch({"shop_domain": "localhost", "access_token": "secret"})


def test_woocommerce_rejects_plain_http_external_store() -> None:
    with pytest.raises(ValueError, match="HTTPS"):
        _validate_store_url("http://example.com")


def test_woocommerce_rejects_private_ip_hosts() -> None:
    with pytest.raises(ValueError, match="عنوان IP"):
        _validate_store_url("https://10.0.0.5")


def test_sheet_connector_rejects_non_google_hosts_before_request() -> None:
    with pytest.raises(ValueError, match="Google"):
        CsvSheetsAdapter().fetch({"sheet_csv_url": "https://169.254.169.254/latest/meta-data"})
