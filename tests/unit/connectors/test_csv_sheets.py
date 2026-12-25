from __future__ import annotations

from pathlib import Path

from connectors.attribution import build_attribution
from connectors.csv_sheets import CsvSheetsAdapter

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_orders_csv() -> None:
    content = (FIXTURES / "orders.csv").read_bytes()
    bundle = CsvSheetsAdapter().parse_upload(content, "orders.csv", "orders")
    assert len(bundle.orders) == 2
    assert len(bundle.order_items) == 2
    assert "phone" not in bundle.orders[0]


def test_attribution_matrix() -> None:
    payload = {
        "orders": [{"id": "1", "ad_set_id": "as-1", "product_id": "p-1"}],
        "order_items": [],
        "ad_spend": [{"ad_set_id": "as-1", "spend": 100, "content_ids": ["p-1"]}],
    }
    attr = build_attribution(payload)
    assert attr.coverage >= 0.7
    assert "p-1" in attr.matrix.get("as-1", {})