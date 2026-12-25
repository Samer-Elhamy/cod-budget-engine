from __future__ import annotations

from datetime import date, timedelta


def bundled_demo_state(*, weeks: int = 12, store_id: str = "demo-store") -> dict:
    start = date.today() - timedelta(weeks=weeks)
    history = []
    for w in range(weeks):
        ws = (start + timedelta(weeks=w)).isoformat()
        history.append(
            {
                "week_start": ws,
                "spend": 5000 + w * 100,
                "revenue": 12000 + w * 200,
                "orders": 80 + w,
                "refusal_rate": 0.18,
                "cash_collected": 9000 + w * 150,
            }
        )
    return {
        "store_id": store_id,
        "week_start": history[-1]["week_start"],
        "budget_weekly": 8000.0,
        "cash_available": 25000.0,
        "currency": "EGP",
        "ad_sets": [
            {
                "id": "as-1",
                "name": "تيشيرت صيفي | M-L",
                "spend_last_week": 2500.0,
                "product_ids": ["p-1"],
                "status": "active",
            },
            {
                "id": "as-2",
                "name": "بنطلون جينز",
                "spend_last_week": 1800.0,
                "product_ids": ["p-2"],
                "status": "active",
            },
        ],
        "products": [
            {
                "id": "p-1",
                "name": "تيشيرت صيفي",
                "category": "tops",
                "price": 350.0,
                "unit_cost": 120.0,
                "ship_cost": 45.0,
                "refusal_cost": 55.0,
                "cod_fee_rate": 0.03,
                "discount_options": [0, 0.1, 0.2],
                "sizes": ["S", "M", "L", "XL"],
                "core_sizes": ["M", "L"],
                "size_weights": {"S": 0.15, "M": 0.35, "L": 0.35, "XL": 0.15},
                "stale_value": 40.0,
            },
            {
                "id": "p-2",
                "name": "بنطلون جينز",
                "category": "bottoms",
                "price": 520.0,
                "unit_cost": 200.0,
                "ship_cost": 50.0,
                "refusal_cost": 60.0,
                "cod_fee_rate": 0.03,
                "discount_options": [0, 0.1],
                "sizes": ["30", "32", "34", "36"],
                "core_sizes": ["32", "34"],
                "size_weights": {"30": 0.2, "32": 0.3, "34": 0.3, "36": 0.2},
                "stale_value": 60.0,
            },
        ],
        "history": history,
        "attribution": {
            "matrix": {"as-1": {"p-1": 1.0}, "as-2": {"p-2": 1.0}},
            "coverage": 0.85,
        },
    }