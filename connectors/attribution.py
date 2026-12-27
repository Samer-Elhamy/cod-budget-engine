from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class AttributionResult:
    matrix: dict[str, dict[str, float]]
    coverage: float
    method: str


def build_attribution(payload: dict[str, Any]) -> AttributionResult:
    orders = payload.get("orders") or []
    order_items = payload.get("order_items") or []
    ad_spend = payload.get("ad_spend") or []

    products_by_order: dict[str, set[str]] = {}
    for item in order_items:
        order_id = str(item.get("order_id"))
        product_id = str(item.get("product_id") or "")
        if order_id and product_id:
            products_by_order.setdefault(order_id, set()).add(product_id)

    matrix: dict[str, dict[str, float]] = {}
    attributed = 0
    seen_orders: set[str] = set()
    for order in orders:
        order_id = str(order.get("id") or order.get("order_id") or "")
        ad_set_id = order.get("ad_set_id") or _ad_set_from_name(order.get("utm_campaign"))
        product_ids = products_by_order.get(order_id) or set()
        if not product_ids and order.get("product_id"):
            product_ids = {str(order["product_id"])}
        if not ad_set_id or not product_ids:
            continue
        if order_id and order_id not in seen_orders:
            attributed += 1
            seen_orders.add(order_id)
        target = matrix.setdefault(str(ad_set_id), {})
        for product_id in product_ids:
            target[product_id] = target.get(product_id, 0.0) + 1.0 / len(product_ids)

    for row in ad_spend:
        ad_set_id = str(row.get("ad_set_id") or row.get("ad_set_name") or "")
        for content_id in row.get("content_ids") or []:
            target = matrix.setdefault(ad_set_id, {})
            target[str(content_id)] = target.get(str(content_id), 0.0) + 0.5

    for ad_set_id, weights in matrix.items():
        total = sum(weights.values()) or 1.0
        matrix[ad_set_id] = {product: weight / total for product, weight in weights.items()}

    coverage = attributed / len(orders) if orders else 0.0
    if ad_spend and coverage < 0.7:
        for row in ad_spend:
            ad_set_id = str(row.get("ad_set_id") or row.get("ad_set_name") or "")
            inferred_product = _product_from_ad_name(ad_set_id)
            if inferred_product and ad_set_id not in matrix:
                matrix[ad_set_id] = {inferred_product: 1.0}

    return AttributionResult(matrix=matrix, coverage=min(1.0, coverage), method="orders_and_content_ids")


def _ad_set_from_name(name: str | None) -> str | None:
    return name.strip() if name else None


def _product_from_ad_name(ad_name: str) -> str | None:
    match = re.search(r"p[\-_]?(\w+)", ad_name, re.I)
    return f"p-{match.group(1)}" if match else None
