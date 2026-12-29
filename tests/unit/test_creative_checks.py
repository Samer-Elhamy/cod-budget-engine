"""Unit tests for product-specific creative offer checks and Fake Provider rules (Step 6)."""

from __future__ import annotations

import copy
import json

import pytest

from agents.creative_checks import validate_creative_offers, validate_creative_output
from gateway.fake_provider import fake_completion
from sim.config import default_store_layout


def _state() -> dict:
    return copy.deepcopy(default_store_layout())


def _discounts(*items: tuple[str, float]) -> list[dict]:
    return [{"product_id": pid, "discount": disc, "reason_ar": "قرار محرك"} for pid, disc in items]


def test_valid_dict_offers_match_catalog_engine_and_constraints() -> None:
    offers = [
        {"product_id": "p1", "discount": 0.1},
        {"product_name": "هودي شتوي", "discount": 0.2, "ad_set_id": "g2"},
    ]
    res = validate_creative_offers(
        offers,
        _state(),
        approved_discounts=_discounts(("p1", 0.1), ("p2", 0.2), ("p3", 0.0)),
        constraints={"max_discount": 0.2, "no_discount_products": ["p4"]},
    )
    assert res["passed"] is True
    assert res["catalog_available"] is True
    assert res["approved_discounts_available"] is True
    assert res["discounts_selected"] is True
    assert res["violations"] == []
    assert res["valid_offers"] == offers
    assert res["rejected_offers"] == []


def test_valid_string_offers_match_catalog_engine_and_constraints() -> None:
    offers = [
        "خصم 10% على تيشيرت قطن",
        "خصم ٢٠% على p2",
    ]
    res = validate_creative_offers(
        offers,
        _state(),
        approved_discounts=_discounts(("p1", 0.1), ("p2", 0.2)),
        constraints={"max_discount": 0.3},
    )
    assert res["passed"] is True
    assert res["violations"] == []
    assert res["valid_offers"] == offers


def test_empty_offers_accepted_when_no_discount_selected_or_missing() -> None:
    res_none = validate_creative_offers([], _state())
    assert res_none["passed"] is True
    assert res_none["approved_discounts_available"] is False
    assert res_none["discounts_selected"] is False
    assert res_none["valid_offers"] == []

    res_zero = validate_creative_offers([], _state(), approved_discounts=_discounts(("p1", 0.0), ("p2", 0.0)))
    assert res_zero["passed"] is True
    assert res_zero["approved_discounts_available"] is True
    assert res_zero["discounts_selected"] is False
    assert res_zero["valid_offers"] == []


def test_non_empty_offers_rejected_when_approved_discounts_missing_or_zero() -> None:
    offer = [{"product_id": "p1", "discount": 0.1}]

    res_missing = validate_creative_offers(offer, _state())
    assert res_missing["passed"] is False
    assert res_missing["valid_offers"] == []
    assert res_missing["rejected_offers"] == offer
    assert res_missing["violations"][0]["code"] == "APPROVED_DISCOUNTS_MISSING"

    res_zero = validate_creative_offers(offer, _state(), approved_discounts=_discounts(("p1", 0.0)))
    assert res_zero["passed"] is False
    assert res_zero["valid_offers"] == []
    assert res_zero["rejected_offers"] == offer
    assert res_zero["violations"][0]["code"] == "NO_DISCOUNT_SELECTED"

    res_empty_list = validate_creative_offers(offer, _state(), approved_discounts=[])
    assert res_empty_list["passed"] is False
    assert res_empty_list["violations"][0]["code"] == "NO_DISCOUNT_SELECTED"


def test_offer_must_match_exact_engine_selected_discount() -> None:
    res = validate_creative_offers(
        [
            {"product_id": "p1", "discount": 0.2},  # engine selected 0.1
            {"product_id": "p3", "discount": 0.1},  # engine selected 0.0
            {"product_id": "p1", "discount": 0.1},  # valid
        ],
        _state(),
        approved_discounts=_discounts(("p1", 0.1), ("p3", 0.0)),
    )
    assert res["passed"] is False
    assert res["valid_offers"] == [{"product_id": "p1", "discount": 0.1}]
    assert [v["code"] for v in res["violations"]] == [
        "DISCOUNT_MISMATCH_ENGINE",
        "NO_DISCOUNT_SELECTED",
    ]
    assert res["violations"][0]["expected"] == 0.1


def test_customer_constraints_max_discount_and_no_discount_products_enforced() -> None:
    res = validate_creative_offers(
        [
            {"product_id": "p1", "discount": 0.2},
            {"product_id": "p2", "discount": 0.1},
        ],
        _state(),
        approved_discounts=_discounts(("p1", 0.2), ("p2", 0.1)),
        constraints={"max_discount": 0.1, "no_discount_products": ["p2"]},
    )
    assert res["passed"] is False
    assert res["valid_offers"] == []
    codes = {v["code"] for v in res["violations"]}
    assert codes == {"EXCEEDS_MAX_DISCOUNT", "PRODUCT_DISCOUNT_FORBIDDEN"}


def test_non_discount_offers_rejected_because_general_ideas_belong_in_angles() -> None:
    res = validate_creative_offers(
        [
            {"product_id": "p1"},
            {"product_id": "p1", "discount": 0.0},
            "عرض خاص على تيشيرت قطن",
        ],
        _state(),
        approved_discounts=_discounts(("p1", 0.1)),
    )
    assert res["passed"] is False
    assert res["valid_offers"] == []
    assert [v["code"] for v in res["violations"]] == [
        "MISSING_DISCOUNT_VALUE",
        "NO_DISCOUNT_SELECTED",
        "MISSING_DISCOUNT_VALUE",
    ]


def test_invalid_and_unknown_offers_are_rejected() -> None:
    offers = [
        {"product_id": "p999", "discount": 0.1},
        {"product_name": "حذاء رياضي غير موجود", "discount": 0.1},
        {"offer_id": "off-1", "discount": 0.1},
        "خصم 10% للطلب الأول",
        "خصم 10% على p10",
    ]
    res = validate_creative_offers(offers, _state(), approved_discounts=_discounts(("p1", 0.1)))
    assert res["passed"] is False
    assert res["valid_offers"] == []
    assert len(res["rejected_offers"]) == len(offers)
    codes = [v["code"] for v in res["violations"]]
    assert codes == [
        "UNKNOWN_PRODUCT_OFFER",
        "UNKNOWN_PRODUCT_OFFER",
        "MISSING_CATALOG_REF",
        "OFFER_NOT_IN_CATALOG",
        "OFFER_NOT_IN_CATALOG",
    ]


def test_discount_not_in_product_catalog_options_rejected() -> None:
    state = _state()
    state["products"][0]["discount_options"] = [0, 0.1]
    res = validate_creative_offers(
        [
            {"product_id": "p1", "discount": 0.3},
            "خصم 25% على تيشيرت قطن",
        ],
        state,
        approved_discounts=_discounts(("p1", 0.1)),
    )
    assert res["passed"] is False
    codes = [v["code"] for v in res["violations"]]
    assert "DISCOUNT_NOT_IN_CATALOG" in codes
    assert "DISCOUNT_MISMATCH_ENGINE" in codes


def test_adset_validation_and_product_mismatch() -> None:
    res = validate_creative_offers(
        [
            {"product_id": "p1", "ad_set_id": "g_unknown", "discount": 0.1},
            {"product_id": "p1", "ad_set_id": "g2", "discount": 0.1},
        ],
        _state(),
        approved_discounts=_discounts(("p1", 0.1)),
    )
    assert res["passed"] is False
    assert [v["code"] for v in res["violations"]] == [
        "UNKNOWN_ADSET_OFFER",
        "OFFER_PRODUCT_ADSET_MISMATCH",
    ]


def test_conflicting_approved_discounts_and_invalid_inputs_fail_closed() -> None:
    res_conflict = validate_creative_offers(
        [{"product_id": "p1", "discount": 0.1}],
        _state(),
        approved_discounts=[
            {"product_id": "p1", "discount": 0.1},
            {"product_id": "p1", "discount": 0.2},
        ],
    )
    assert res_conflict["passed"] is False
    assert res_conflict["valid_offers"] == []
    assert any(v["code"] == "CONFLICTING_APPROVED_DISCOUNTS" for v in res_conflict["violations"])

    res_bad_constraints = validate_creative_offers(
        [{"product_id": "p1", "discount": 0.1}],
        _state(),
        approved_discounts=_discounts(("p1", 0.1)),
        constraints={"max_discount": "bad"},
    )
    assert res_bad_constraints["passed"] is False
    assert res_bad_constraints["violations"][0]["code"] == "INVALID_CONSTRAINTS_INPUT"

    res_bad_list = validate_creative_offers("not-a-list", _state(), approved_discounts=_discounts(("p1", 0.1)))
    assert res_bad_list["passed"] is False
    assert res_bad_list["violations"][0]["code"] == "INVALID_OFFERS_INPUT"

    res_no_cat = validate_creative_offers([{"product_id": "p1", "discount": 0.1}], {}, approved_discounts=_discounts(("p1", 0.1)))
    assert res_no_cat["passed"] is False
    assert res_no_cat["catalog_available"] is False
    assert res_no_cat["violations"][0]["code"] == "CATALOG_MISSING"


def test_conflicting_discount_keys_in_single_offer_rejected() -> None:
    res = validate_creative_offers(
        [{"product_id": "p1", "discount": 0.1, "discount_rate": 0.2}],
        _state(),
        approved_discounts=_discounts(("p1", 0.1)),
    )
    assert res["passed"] is False
    assert res["violations"][0]["code"] == "CONFLICTING_DISCOUNT_VALUES"


@pytest.mark.parametrize("bad_discount", [True, float("nan"), float("inf"), "0.1", None])
def test_invalid_discount_values_rejected(bad_discount) -> None:
    res = validate_creative_offers(
        [{"product_id": "p1", "discount": bad_discount}],
        _state(),
        approved_discounts=_discounts(("p1", 0.1)),
    )
    assert res["passed"] is False
    assert res["violations"][0]["code"] == "INVALID_DISCOUNT_VALUE"


def test_validate_creative_output_contract_checks() -> None:
    approved = _discounts(("p1", 0.1))
    assert validate_creative_output("bad", _state(), approved_discounts=approved)["violations"][0]["code"] == "INVALID_CREATIVE_OUTPUT"
    assert validate_creative_output({"angles": []}, _state(), approved_discounts=approved)["violations"][0]["code"] == "MISSING_OFFERS_FIELD"
    ok = validate_creative_output(
        {"angles": ["عرض COD بدون مقدم"], "offers": [{"product_id": "p1", "discount": 0.1}]},
        _state(),
        approved_discounts=approved,
    )
    assert ok["passed"] is True


def test_fake_provider_creative_angles_and_product_specific_offers() -> None:
    sys_msg = {"role": "system", "content": "أنت «استراتيجي إبداعي» لمتاجر ملابس COD. أخرج JSON: angles[], offers[]."}

    # No approved discounts -> non-discount angles, empty offers
    r_empty = fake_completion([sys_msg, {"role": "user", "content": "زاوية جديدة"}])
    parsed_empty = json.loads(r_empty["content"])
    assert parsed_empty["offers"] == []
    assert parsed_empty["angles"]
    assert all("%" not in a and "خصم" not in a for a in parsed_empty["angles"])

    # With approved discounts + constraints + catalog -> only matching allowed offers
    tools = [
        {"approved_discounts": _discounts(("p1", 0.1), ("p2", 0.2), ("p3", 0.0), ("p4", 0.1), ("p_missing", 0.1))},
        {"constraints": {"max_discount": 0.1, "no_discount_products": ["p4"]}},
        {
            "catalog_products": [
                {"id": "p1", "name": "تيشيرت قطن", "discount_options": [0, 0.1]},
                {"id": "p2", "name": "هودي شتوي", "discount_options": [0, 0.1, 0.2]},
                {"id": "p3", "name": "بنطلون", "discount_options": [0, 0.1]},
                {"id": "p4", "name": "فستان", "discount_options": [0, 0.1]},
            ]
        },
    ]
    ctx_msg = {"role": "user", "content": json.dumps({"state_summary": {}, "tools": tools}, ensure_ascii=False)}
    r_with = fake_completion([sys_msg, {"role": "user", "content": "أفكار عروض"}, ctx_msg])
    parsed_with = json.loads(r_with["content"])
    assert parsed_with["offers"] == [{"product_id": "p1", "discount": 0.1}]
    assert all("%" not in a and "خصم" not in a for a in parsed_with["angles"])
