from __future__ import annotations

from backend.app.services.state_builder import _derive_size_weights, _history_from_payload


def test_returned_orders_are_counted_as_delivered_subsets() -> None:
    payload = {
        "orders": [
            {
                "order_id": "O-1",
                "order_date": "2026-12-21",
                "ad_set_id": "AD-1",
                "shipping_status": "returned",
                "total": 300.0,
            }
        ],
        "order_items": [
            {
                "order_id": "O-1",
                "product_id": "P-1",
                "size": "M",
                "quantity": 1,
                "line_total": 300.0,
            }
        ],
    }

    history = _history_from_payload(payload, {"AD-1": {"P-1": 1.0}})

    assert len(history) == 1
    row = history[0]
    assert row["orders"] == 1
    assert row["delivered"] == 1
    assert row["returned"] == 1
    assert row["refused"] == 0
    assert row["returned"] <= row["delivered"]


def test_size_weights_follow_recent_order_mix_not_inventory_mix() -> None:
    history = [
        {
            "week_start": "2026-12-07",
            "product_id": "P-1",
            "size_sales": {"M": 30, "L": 10},
        },
        {
            "week_start": "2026-12-14",
            "product_id": "P-1",
            "size_sales": {"M": 10, "L": 10},
        },
    ]

    weights = _derive_size_weights(
        history,
        "P-1",
        inventory_sizes={"S": 100, "M": 0, "L": 0},
        core_sizes=["M"],
    )

    assert weights == {"L": 0.25, "M": 0.75, "S": 0.0}


def test_size_weights_use_uniform_cold_start_not_inventory_proportions() -> None:
    weights = _derive_size_weights(
        [],
        "P-1",
        inventory_sizes={"S": 5, "M": 50, "L": 5},
        core_sizes=["M"],
    )

    assert weights == {"L": 1 / 3, "M": 1 / 3, "S": 1 / 3}
