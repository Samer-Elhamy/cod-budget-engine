from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class CanonicalBundle:
    """Canonical store payload after adapter normalization."""

    orders: list[dict[str, Any]] = field(default_factory=list)
    order_items: list[dict[str, Any]] = field(default_factory=list)
    inventory: list[dict[str, Any]] = field(default_factory=list)
    ad_spend: list[dict[str, Any]] = field(default_factory=list)
    shipments: list[dict[str, Any]] = field(default_factory=list)
    products: list[dict[str, Any]] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "orders": self.orders,
            "order_items": self.order_items,
            "inventory": self.inventory,
            "ad_spend": self.ad_spend,
            "shipments": self.shipments,
            "products": self.products,
            "meta": self.meta,
        }


class StoreAdapter(ABC):
    name: str

    @abstractmethod
    def fetch(self, credentials: dict[str, Any], **kwargs: Any) -> CanonicalBundle:
        raise NotImplementedError

    @abstractmethod
    def parse_upload(self, content: bytes, filename: str, kind: str) -> CanonicalBundle:
        raise NotImplementedError


CANONICAL_KINDS = frozenset(
    {
        "orders", "order_items", "products", "inventory", "ad_spend",
        "shipments", "meta_report", "tiktok_report", "google_ads",
    }
)
