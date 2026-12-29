"""Unit tests for standalone constraint range and store-ID checks."""

from __future__ import annotations

import copy

import pytest

from agents.constraint_checks import load_constraint_schema, validate_constraints
from sim.config import default_store_layout


def _state() -> dict:
    return copy.deepcopy(default_store_layout())


def test_valid_constraints_and_store_ids_pass() -> None:
    constraints = {
        "max_change_pct": 0.25,
        "min_budget_per_adset": 500,
        "max_budget_per_adset": 5000,
        "cash_floor": 1000,
        "excluded_ad_sets": ["g5"],
        "pinned": {"g1": 1500, "g2": 2000},
        "max_discount": 0.2,
        "no_discount_products": ["p4"],
    }
    res = validate_constraints(constraints, _state())
    assert res["passed"] is True
    assert res["violations"] == []


def test_schema_ranges_loaded_from_contract() -> None:
    schema = load_constraint_schema()
    assert schema["properties"]["max_change_pct"]["minimum"] == 0.2
    assert schema["properties"]["max_change_pct"]["maximum"] == 0.3
    assert schema["properties"]["max_discount"]["enum"] == [0, 0.1, 0.2, 0.3]


@pytest.mark.parametrize(
    ("constraints", "expected_field"),
    [
        ({"max_change_pct": 0.1}, "max_change_pct"),
        ({"max_change_pct": 0.5}, "max_change_pct"),
        ({"min_budget_per_adset": -1}, "min_budget_per_adset"),
        ({"max_budget_per_adset": -10}, "max_budget_per_adset"),
        ({"max_discount": 0.15}, "max_discount"),
        ({"max_discount": 0.5}, "max_discount"),
        ({"pinned": {"g1": -50}}, "pinned.g1"),
    ],
)
def test_out_of_range_values_return_actionable_errors(constraints: dict, expected_field: str) -> None:
    res = validate_constraints(constraints, _state())
    assert res["passed"] is False
    match = [v for v in res["violations"] if v.get("field") == expected_field]
    assert match
    assert match[0]["code"] == "OUT_OF_RANGE"
    assert "allowed" in match[0]
    assert match[0]["message_ar"]


def test_negative_cash_floor_allowed_by_schema_non_finite_rejected() -> None:
    assert validate_constraints({"cash_floor": -500}, _state())["passed"] is True
    for bad in (float("nan"), float("inf"), float("-inf"), True, "100"):
        res = validate_constraints({"cash_floor": bad}, _state())
        assert res["passed"] is False
        assert res["violations"][0]["code"] == "INVALID_TYPE"


def test_unknown_adset_and_product_ids_rejected() -> None:
    res = validate_constraints(
        {
            "excluded_ad_sets": ["g1", "g_missing"],
            "pinned": {"g_unknown": 500},
            "no_discount_products": ["p_unknown"],
        },
        _state(),
    )
    assert res["passed"] is False
    by_code = {(v["code"], v.get("ad_set_id") or v.get("product_id")) for v in res["violations"]}
    assert ("UNKNOWN_ADSET_ID", "g_missing") in by_code
    assert ("UNKNOWN_ADSET_ID", "g_unknown") in by_code
    assert ("UNKNOWN_PRODUCT_ID", "p_unknown") in by_code


def test_cross_field_conflicts_rejected() -> None:
    res = validate_constraints(
        {
            "min_budget_per_adset": 3000,
            "max_budget_per_adset": 2000,
            "excluded_ad_sets": ["g1"],
            "pinned": {"g1": 500, "g2": 1000, "g3": 5000},
        },
        _state(),
    )
    assert res["passed"] is False
    codes = {v["code"] for v in res["violations"]}
    assert {
        "MIN_EXCEEDS_MAX_BUDGET",
        "PIN_EXCLUDED_CONFLICT",
        "PIN_BELOW_MIN_BUDGET",
        "PIN_ABOVE_MAX_BUDGET",
    }.issubset(codes)


def test_missing_store_ids_and_invalid_inputs_rejected() -> None:
    assert validate_constraints("bad", _state())["violations"][0]["code"] == "INVALID_CONSTRAINTS_INPUT"

    res_unknown_field = validate_constraints({"foo": 1}, _state())
    assert res_unknown_field["passed"] is False
    assert res_unknown_field["violations"][0]["code"] == "UNKNOWN_CONSTRAINT_FIELD"

    res_no_store = validate_constraints(
        {"excluded_ad_sets": ["g1"], "pinned": {"g2": 100}, "no_discount_products": ["p1"]},
        {},
    )
    assert res_no_store["passed"] is False
    assert {v["code"] for v in res_no_store["violations"]} == {
        "STORE_ADSETS_MISSING",
        "STORE_PRODUCTS_MISSING",
    }

    res_dup = validate_constraints({"excluded_ad_sets": ["g1", "g1"]}, _state())
    assert res_dup["passed"] is False
    assert res_dup["violations"][0]["code"] == "DUPLICATE_ID"

    res_types = validate_constraints(
        {"max_change_pct": None, "excluded_ad_sets": "g1", "pinned": ["g1"]},
        _state(),
    )
    assert res_types["passed"] is False
    assert all(v["code"] == "INVALID_TYPE" for v in res_types["violations"])

    # Empty ID collections without store state are allowed (no IDs to look up).
    res_empty_no_state = validate_constraints(
        {"max_change_pct": 0.25, "excluded_ad_sets": [], "pinned": {}, "no_discount_products": []},
        None,
    )
    assert res_empty_no_state["passed"] is True
