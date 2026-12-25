"""Simulator configuration and true-parameter templates."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SimConfig:
    seed: int = 42
    weeks: int = 12
    days_per_week: int = 7
    courier_settlement_lag_days: int = 3
    return_after_delivery_days: int = 14
    refusal_return_lag_days: int = 5
    max_delivery_window_days: int = 7
    # Meta learning-phase penalty when weekly budget change > 30%
    learning_phase_penalty: float = 0.85
    learning_phase_change_threshold: float = 0.30
    x_learn_cpa_multiplier: float = 50.0
    attribution_coverage: float = 0.78
    g_max: float = 2.5
    size_stockout_penalty: float = 0.35
    impression_cpm_egp: float = 45.0
    ctr: float = 0.022
    cvr_base: float = 0.018
    active_cause_ids: list[str] = field(default_factory=list)
    sealed_cause_ids: list[str] = field(default_factory=list)


def default_true_params() -> dict[str, dict[str, float]]:
    """Ground-truth per-product simulator parameters (oracle / reference)."""
    base = {
        "a": 12.0,
        "b": 3.0,
        "kappa": 800.0,
        "lam": 0.55,
        "r0": 0.12,
        "rho": 0.18,
        "kappa_r": 1200.0,
        "eps": 1.35,
    }
    variants = {
        "p1": {**base, "a": 14.0, "b": 2.5, "kappa": 900.0},
        "p2": {**base, "a": 10.0, "b": 4.0, "kappa": 700.0, "eps": 1.5},
        "p3": {**base, "a": 11.0, "b": 3.5, "kappa": 850.0, "r0": 0.14},
        "p4": {**base, "a": 9.0, "b": 5.0, "kappa": 650.0},
    }
    return variants


def default_store_layout() -> dict[str, Any]:
    """Static catalog: ad sets, products, attribution matrix."""
    products = [
        {
            "id": "p1",
            "name": "تيشيرت قطن",
            "category": "tops",
            "price": 299.0,
            "unit_cost": 95.0,
            "ship_cost": 45.0,
            "refusal_cost": 35.0,
            "cod_fee_rate": 0.02,
            "discount_options": [0, 0.1, 0.2, 0.3],
            "sizes": {"S": 40, "M": 55, "L": 50, "XL": 30},
            "core_sizes": ["M", "L"],
            "size_weights": {"S": 0.18, "M": 0.32, "L": 0.32, "XL": 0.18},
            "stale_value": 70.0,
        },
        {
            "id": "p2",
            "name": "هودي شتوي",
            "category": "outerwear",
            "price": 549.0,
            "unit_cost": 210.0,
            "ship_cost": 55.0,
            "refusal_cost": 45.0,
            "cod_fee_rate": 0.02,
            "discount_options": [0, 0.1, 0.2, 0.3],
            "sizes": {"S": 25, "M": 40, "L": 38, "XL": 22},
            "core_sizes": ["M", "L"],
            "size_weights": {"S": 0.15, "M": 0.35, "L": 0.35, "XL": 0.15},
            "stale_value": 150.0,
        },
        {
            "id": "p3",
            "name": "بنطلون جينز",
            "category": "bottoms",
            "price": 399.0,
            "unit_cost": 130.0,
            "ship_cost": 50.0,
            "refusal_cost": 40.0,
            "cod_fee_rate": 0.02,
            "discount_options": [0, 0.1, 0.2, 0.3],
            "sizes": {"30": 20, "32": 35, "34": 40, "36": 25},
            "core_sizes": ["32", "34"],
            "size_weights": {"30": 0.15, "32": 0.35, "34": 0.35, "36": 0.15},
            "stale_value": 90.0,
        },
        {
            "id": "p4",
            "name": "فستان صيفي",
            "category": "dresses",
            "price": 449.0,
            "unit_cost": 155.0,
            "ship_cost": 50.0,
            "refusal_cost": 42.0,
            "cod_fee_rate": 0.02,
            "discount_options": [0, 0.1, 0.2, 0.3],
            "sizes": {"S": 28, "M": 42, "L": 35},
            "core_sizes": ["M"],
            "size_weights": {"S": 0.25, "M": 0.45, "L": 0.30},
            "stale_value": 110.0,
        },
    ]
    ad_sets = [
        {
            "id": "g1",
            "name": "Prospecting - Tees",
            "product_ids": ["p1"],
            "status": "active",
        },
        {
            "id": "g2",
            "name": "Prospecting - Hoodies",
            "product_ids": ["p2"],
            "status": "active",
        },
        {
            "id": "g3",
            "name": "Catalog - Denim",
            "product_ids": ["p3"],
            "status": "active",
        },
        {
            "id": "g4",
            "name": "Retarget - Dresses",
            "product_ids": ["p4"],
            "status": "active",
        },
        {
            "id": "g5",
            "name": "Mixed - Essentials",
            "product_ids": ["p1", "p3"],
            "status": "active",
        },
    ]
    matrix: dict[str, dict[str, float]] = {}
    for g in ad_sets:
        ids = g["product_ids"]
        share = 1.0 / len(ids)
        matrix[g["id"]] = {pid: share for pid in ids}
    return {
        "store_id": "demo_egy_cod",
        "budget_weekly": 18_000.0,
        "cash_available": 42_000.0,
        "currency": "EGP",
        "ad_sets": ad_sets,
        "products": products,
        "attribution": {"matrix": matrix, "coverage": 0.78},
    }