"""Unit tests for standalone creative offer catalog checks."""

from __future__ import annotations

import copy

import pytest

from agents.creative_checks import validate_creative_offers, validate_creative_output
from sim.config import default_store_layout


def _state() -> dict:
    return copy.deepcopy(default_store_layout())


def test_valid_dict_offers_pass_against_catalog() -> None:
    offers = [
        {"product_id": "p1", "discount": 0.1},
        {"product_name": "هودي شتوي", "discount": 0.2, "ad_set_id": "g2"},
        {"product_id": "p3"},
    ]
    res = validate_creative_offers(offers, _state())
    assert res["passed"] is True
    assert res["catalog_available"] is True
    assert res["violations"] == []
    assert res["valid_offers"] == offers
    assert res["rejected_offers"] == []


def test_valid_string_offers_pass_against_catalog() -> None:
    offers = [
        "خصم 10% على تيشيرت قطن",
        "خصم ٢٠% على p2",
        "عرض خاص على فستان صيفي",
    ]
    res = validate_creative_offers(offers, _state())
    assert res["passed"] is True
    assert res["violations"] == []
    assert res["valid_offers"] == offers


def test_invalid_and_unknown_offers_are_rejected() -> None:
    offers = [
        {"product_id": "p999", "discount": 0.1},
        {"product_name": "حذاء رياضي غير موجود", "discount": 0.1},
        {"offer_id": "off-1"},
        "خصم 10% للطلب الأول",
        "خصم 10% على p10",
    ]
    res = validate_creative_offers(offers, _state())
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
    )
    assert res["passed"] is False
    assert [v["code"] for v in res["violations"]] == [
        "DISCOUNT_NOT_IN_CATALOG",
        "DISCOUNT_NOT_IN_CATALOG",
    ]
    assert res["violations"][0]["allowed"] == [0.0, 0.1]


def test_adset_validation_and_product_mismatch() -> None:
    res = validate_creative_offers(
        [
            {"product_id": "p1", "ad_set_id": "g_unknown"},
            {"product_id": "p1", "ad_set_id": "g2"},
        ],
        _state(),
    )
    assert res["passed"] is False
    assert [v["code"] for v in res["violations"]] == [
        "UNKNOWN_ADSET_OFFER",
        "OFFER_PRODUCT_ADSET_MISMATCH",
    ]


def test_mixed_valid_and_invalid_offers_reported_separately() -> None:
    good = {"product_id": "p1", "discount": 0.1}
    bad = {"product_id": "missing_sku", "discount": 0.1}
    res = validate_creative_offers([good, bad], _state())
    assert res["passed"] is False
    assert res["valid_offers"] == [good]
    assert res["rejected_offers"] == [bad]
    assert len(res["violations"]) == 1
    assert res["violations"][0]["index"] == 1


@pytest.mark.parametrize("bad_discount", [True, float("nan"), float("inf"), "0.1", None])
def test_invalid_discount_values_rejected(bad_discount) -> None:
    res = validate_creative_offers([{"product_id": "p1", "discount": bad_discount}], _state())
    assert res["passed"] is False
    assert res["violations"][0]["code"] == "INVALID_DISCOUNT_VALUE"


def test_missing_catalog_and_missing_invalid_inputs() -> None:
    res_empty = validate_creative_offers([], _state())
    assert res_empty["passed"] is True
    assert res_empty["violations"] == []

    res_no_cat = validate_creative_offers([{"product_id": "p1"}], {})
    assert res_no_cat["passed"] is False
    assert res_no_cat["catalog_available"] is False
    assert res_no_cat["violations"][0]["code"] == "CATALOG_MISSING"

    res_bad_list = validate_creative_offers("not-a-list", _state())
    assert res_bad_list["passed"] is False
    assert res_bad_list["violations"][0]["code"] == "INVALID_OFFERS_INPUT"

    res_bad_item = validate_creative_offers(["   ", 123, None], _state())
    assert res_bad_item["passed"] is False
    assert [v["code"] for v in res_bad_item["violations"]] == [
        "INVALID_OFFER_FORMAT",
        "INVALID_OFFER_FORMAT",
        "INVALID_OFFER_FORMAT",
    ]


def test_validate_creative_output_contract_checks() -> None:
    assert validate_creative_output("bad", _state())["violations"][0]["code"] == "INVALID_CREATIVE_OUTPUT"
    assert validate_creative_output({"angles": []}, _state())["violations"][0]["code"] == "MISSING_OFFERS_FIELD"
    ok = validate_creative_output({"angles": ["a1"], "offers": [{"product_id": "p1", "discount": 0.1}]}, _state())
    assert ok["passed"] is True
