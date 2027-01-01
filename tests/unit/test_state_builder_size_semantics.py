from __future__ import annotations

import pytest

from backend.app.services.state_builder import _classify_status, _derive_size_weights, _history_from_payload
from core.estimate import _return_rate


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
        "shipments": [
            {
                "shipment_id": "S-1",
                "order_id": "O-1",
                "status": "delivered",
                "delivered_at": "2026-12-22",
                "updated_at": "2026-12-22T12:00:00",
            },
            {
                "shipment_id": "S-2",
                "order_id": "O-1",
                "status": "returned",
                "updated_at": "2026-12-24T12:00:00",
            },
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

    assert weights == {"L": 1 / 3, "M": 2 / 3, "S": 0.0}


def test_size_weights_use_uniform_cold_start_not_inventory_proportions() -> None:
    weights = _derive_size_weights(
        [],
        "P-1",
        inventory_sizes={"S": 5, "M": 50, "L": 5},
        core_sizes=["M"],
    )

    assert weights == {"L": 1 / 3, "M": 1 / 3, "S": 1 / 3}

def test_return_to_sender_without_delivery_evidence_is_not_a_post_delivery_return() -> None:
    payload = {
        "orders": [
            {
                "order_id": "O-2",
                "order_date": "2026-12-21",
                "ad_set_id": "AD-1",
                "shipping_status": "returned",
                "total": 300.0,
            }
        ],
        "order_items": [
            {
                "order_id": "O-2",
                "product_id": "P-1",
                "size": "M",
                "quantity": 1,
                "line_total": 300.0,
            }
        ],
        "shipments": [
            {
                "shipment_id": "S-3",
                "order_id": "O-2",
                "status": "returned",
                "updated_at": "2026-12-24T12:00:00",
            }
        ],
    }

    history = _history_from_payload(payload, {"AD-1": {"P-1": 1.0}})

    assert len(history) == 1
    assert history[0]["delivered"] == 0
    assert history[0]["returned"] == 0


def test_size_weights_exclude_current_and_future_weeks() -> None:
    history = [
        {
            "week_start": "2026-12-07",
            "product_id": "P-1",
            "size_sales": {"M": 8, "L": 2},
        },
        {
            "week_start": "2026-12-14",
            "product_id": "P-1",
            "size_sales": {"M": 1, "L": 9},
        },
    ]

    weights = _derive_size_weights(
        history,
        "P-1",
        inventory_sizes={"M": 20, "L": 20},
        core_sizes=["M"],
        before_week="2026-12-14",
    )

    assert weights == {"L": 0.2, "M": 0.8}



def test_missing_order_status_is_safe_and_unclassified() -> None:
    assert _classify_status(None) is None
    assert _classify_status("") is None



def test_legacy_return_counts_cannot_exceed_delivered_orders() -> None:
    history = [
        {
            "week_start": "2026-12-01",
            "product_id": "P-1",
            "delivered": 1,
            "returned": 5,
        },
        {
            "week_start": "2026-12-08",
            "product_id": "P-1",
            "delivered": 0,
            "returned": 0,
        },
        {
            "week_start": "2026-12-15",
            "product_id": "P-1",
            "delivered": 0,
            "returned": 0,
        },
    ]
    assert _return_rate({"history": history}, "P-1") == pytest.approx(3 / 51)
