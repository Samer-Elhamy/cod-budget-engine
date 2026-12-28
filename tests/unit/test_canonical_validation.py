from __future__ import annotations

from connectors.store_adapter import CanonicalBundle
from connectors.validation import validate_bundle


def test_valid_canonical_order_bundle_passes() -> None:
    bundle = CanonicalBundle(
        orders=[{"id": "o-1", "order_date": "2026-12-18", "total": 500}],
        order_items=[{"order_id": "o-1", "product_id": "p-1", "size": "M", "quantity": 1, "line_total": 500}],
        inventory=[{"product_id": "p-1", "size": "M", "quantity": 8}],
        ad_spend=[{"ad_set_id": "ad-1", "date": "2026-12-20", "spend": 100}],
        shipments=[{"shipment_id": "s-1", "order_id": "o-1", "status": "delivered"}],
        products=[{
            "id": "p-1", "price": 500, "unit_cost": 200, "ship_cost": 30,
            "refusal_cost": 40, "cod_fee_rate": 0.03, "stale_value": 20,
        }],
    )
    assert validate_bundle(bundle) == []


def test_invalid_financial_and_identity_values_are_rejected() -> None:
    bundle = CanonicalBundle(
        orders=[{"id": "", "order_date": "not-a-date", "total": -1}],
        ad_spend=[{"ad_set_id": "", "date": "2026-12-20", "spend": float("nan")}],
        inventory=[{"product_id": "p-1", "size": "M", "quantity": -1}],
    )
    errors = validate_bundle(bundle)
    assert {error["kind"] for error in errors} >= {"orders", "ad_spend", "inventory"}
    assert len(errors) >= 5


def test_truncated_connector_payload_is_not_accepted() -> None:
    bundle = CanonicalBundle(meta={"source": "test", "truncated": True})
    errors = validate_bundle(bundle)
    assert any(error["column"] == "pagination" for error in errors)
