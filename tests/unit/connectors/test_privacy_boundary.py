from __future__ import annotations

from connectors.csv_sheets import CsvSheetsAdapter


def test_orders_csv_scrubs_pii_at_connector_boundary() -> None:
    csv_text = (
        "order_id,order_date,product_id,size,quantity,total,customer_phone,note\n"
        "1001,2025-01-02,p-1,M,1,350,01012345678,اتصل على محمد\n"
    )
    bundle = CsvSheetsAdapter().parse_upload(csv_text.encode("utf-8"), "orders.csv", "orders")
    assert len(bundle.orders) == 1
    order = bundle.orders[0]
    raw = str(order.values())
    assert "01012345678" not in raw
    assert order.get("customer_phone") not in (None, "01012345678")