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

    item_product: dict[str, str] = {}
    for it in order_items:
        item_product[str(it.get("order_id"))] = str(it.get("product_id"))

    matrix: dict[str, dict[str, float]] = {}
    attributed = 0
    for order in orders:
        oid = str(order.get("id"))
        ad_set = order.get("ad_set_id") or _ad_set_from_name(order.get("utm_campaign"))
        pid = order.get("product_id") or item_product.get(oid)
        if not ad_set or not pid:
            continue
        attributed += 1
        matrix.setdefault(str(ad_set), {})
        matrix[str(ad_set)][str(pid)] = matrix[str(ad_set)].get(str(pid), 0.0) + 1.0

    for row in ad_spend:
        aid = str(row.get("ad_set_id") or row.get("ad_set_name"))
        for cid in row.get("content_ids") or []:
            matrix.setdefault(aid, {})
            matrix[aid][str(cid)] = matrix[aid].get(str(cid), 0.0) + 0.5

    for aid in matrix:
        total = sum(matrix[aid].values()) or 1.0
        matrix[aid] = {p: w / total for p, w in matrix[aid].items()}

    coverage = attributed / len(orders) if orders else 0.0
    if ad_spend and coverage < 0.7:
        for row in ad_spend:
            aid = str(row.get("ad_set_id") or row.get("ad_set_name"))
            pid = _product_from_ad_name(aid)
            if pid:
                matrix.setdefault(aid, {pid: 1.0})

    return AttributionResult(matrix=matrix, coverage=min(1.0, coverage), method="content_ids_and_naming")


def _ad_set_from_name(name: str | None) -> str | None:
    if not name:
        return None
    return name.strip()


def _product_from_ad_name(ad_name: str) -> str | None:
    m = re.search(r"p[\-_]?(\w+)", ad_name, re.I)
    if m:
        return f"p-{m.group(1)}"
    return None