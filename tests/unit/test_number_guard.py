"""Offline unit tests for evidence-based Number Grounding."""

from __future__ import annotations

import json
import os
from unittest.mock import patch

from agents import ask_team, creative, number_guard, translate_constraints
from agents.roles.base import run_agent_step
from gateway.client import CompletionResult, reset_gateway


def _sample_evidence() -> number_guard.EvidenceIndex:
    return number_guard.build_evidence_index(
        tool_results=[
            {
                "metrics_summary": {
                    "profit_week": 1500,
                    "profit_prev": 2000,
                    "reject_rate": 0.354,
                    "roas": 1.25,
                    "spend": 12000,
                    "cash_collected": -500,
                    "orders": 50,
                    "ad_set_id": "g50",
                    "week_start": "2025-01-06",
                }
            },
            {
                "plan_week": {
                    "allocations": [
                        {"ad_set_id": "adset_9", "budget": 100000, "prev_budget": 100},
                        {"ad_set_id": "adset_10", "budget": 200},
                    ]
                }
            },
        ],
        state_summary={"profit_week": 1500, "roas": 1.25},
    )


def test_supported_integer_and_formatting_preserved() -> None:
    ev = _sample_evidence()
    text = "Weekly profit is 1,500 and orders are 50."
    report = number_guard.verify_text(text, ev)
    assert report.cleaned_text == text
    assert report.flags == []
    assert report.all_grounded
    assert len(report.claims) == 2
    assert report.claims[0].matched_fields[0] == "profit_week"
    assert report.claims[1].matched_fields[0] == "orders"


def test_supported_decimal_values() -> None:
    ev = _sample_evidence()
    text = "ROAS reached 1.25 this week."
    report = number_guard.verify_text(text, ev)
    assert report.cleaned_text == text
    assert report.flags == []
    assert report.claims[0].status == "grounded"
    assert report.claims[0].match_type == "exact"


def test_supported_percentages_exact_and_rounded_and_arabic() -> None:
    ev = _sample_evidence()
    # Exact scaled match (0.354 -> 35.4%) and rounded integer match (0.354 -> 35%)
    report = number_guard.verify_text(
        "معدل الرفض 35.4% (تقريباً 35٪) مقارنة بمستوى reject rate 0.354.",
        ev,
    )
    assert report.flags == []
    assert report.all_grounded
    assert report.claims[0].match_type == "percent_scaled"
    assert report.claims[1].match_type == "percent_rounded"
    assert report.claims[2].match_type == "exact"


def test_supported_currency_egp_and_scale_suffix() -> None:
    ev = _sample_evidence()
    text = "الربح 1,500 ج.م والصرف 12,000 جنيه والميزانية 100k EGP (100,000EGP)."
    report = number_guard.verify_text(text, ev)
    assert report.flags == []
    assert report.cleaned_text == text
    assert all(c.status == "grounded" for c in report.claims)


def test_negative_values_and_sign_mismatch() -> None:
    ev = _sample_evidence()
    # cash_collected is -500 -> -500 is grounded, +500 is sign_mismatch
    ok_rep = number_guard.verify_text("Cash collected is -500 EGP.", ev)
    assert ok_rep.flags == []
    assert ok_rep.claims[0].status == "grounded"

    bad_rep = number_guard.verify_text("Cash collected is 500 EGP.", ev)
    assert bad_rep.claims[0].status == "sign_mismatch"
    assert "500" in bad_rep.flags
    assert "[NUM?]" in bad_rep.cleaned_text

    # profit_week is +1500 -> -1500 is sign_mismatch
    bad_prof = number_guard.verify_text("Profit this week was -1500 EGP.", ev)
    assert bad_prof.claims[0].status == "sign_mismatch"
    assert "-1500" in bad_prof.flags


def test_numerical_ranges_supported_and_partial_unsupported() -> None:
    ev = _sample_evidence()
    ok_en = number_guard.verify_text("Budget range 100-200 EGP.", ev)
    assert ok_en.flags == []
    assert ok_en.claims[0].claim.is_range is True
    assert ok_en.claims[0].status == "grounded"
    assert ok_en.claims[0].match_type == "range"

    ok_ar = number_guard.verify_text("نطاق الميزانية من 100 إلى 200 جنيه.", ev)
    assert ok_ar.flags == []
    assert ok_ar.claims[0].status == "grounded"

    bad_range = number_guard.verify_text("Budget range 100–999 EGP.", ev)
    assert bad_range.claims[0].status == "unsupported"
    assert bad_range.flags == ["100–999"]
    assert "[NUM?]" in bad_range.cleaned_text


def test_unsupported_numbers_including_bypass_shapes() -> None:
    ev = _sample_evidence()
    cases = [
        ("Budget is 1e9", "1e9"),
        ("Spend 99k EGP", "99k"),
        ("Profit 5000EGP", "5000"),
        ("Metric budget_50000", "50000"),
        ("ROAS3.5 looks great", "3.5"),
        ("Magic default 20% discount", "20%"),
        ("Magic default 30% cap", "30%"),
    ]
    for text, expected_flag in cases:
        report = number_guard.verify_text(text, ev)
        assert expected_flag in report.flags, f"Expected {expected_flag} flagged for {text!r}, got {report.flags}"
        assert "[NUM?]" in report.cleaned_text, f"Expected [NUM?] marker in {report.cleaned_text!r}"


def test_metadata_excluded_from_evidence() -> None:
    ev = _sample_evidence()
    allowed = number_guard.collect_allowed_numbers(
        [{"profit_week": 500, "ad_set_id": "g50", "week_start": "2025-01-06"}]
    )
    assert "500" in allowed
    for leak in ("2025", "01", "06", "50", "20", "30"):
        assert leak not in allowed, f"Metadata/magic token {leak} leaked into allowed: {allowed}"

    # Reject rate 2025% must NOT be grounded by week_start "2025-01-06"
    rep = number_guard.verify_text("Reject rate 2025%.", ev)
    assert rep.claims[0].status == "unsupported"
    assert "2025%" in rep.flags


def test_ambiguous_sources_and_repeated_numbers_different_contexts() -> None:
    ev = number_guard.build_evidence_index(
        tool_results=[
            {
                "metrics_summary": {
                    "orders": 50,
                    "spend": 50,
                    "roas": 1.5,
                    "profit_week": 500,
                    "profit_prev": 500,
                }
            }
        ]
    )
    # Conflicting metrics without metric cue -> ambiguous (NOT silently stamped grounded)
    amb = number_guard.verify_text("القيمة 50.", ev)
    assert amb.claims[0].status == "ambiguous"
    assert amb.ambiguous_flags == ["50"]
    assert amb.cleaned_text == "القيمة 50."  # non-strict preserves text while flagging

    amb_strict = number_guard.verify_text("القيمة 50.", ev, strict_ambiguous=True)
    assert amb_strict.flags == ["50"]
    assert "[NUM?]" in amb_strict.cleaned_text

    # Same value disambiguated by metric cue -> grounded
    ok_orders = number_guard.verify_text("الطلبات 50 هذا الأسبوع.", ev)
    assert ok_orders.claims[0].status == "grounded"
    assert ok_orders.claims[0].matched_fields == ("orders",)

    # Same value attached to a conflicting metric -> metric_mismatch
    bad_roas = number_guard.verify_text("ROAS is 50.", ev)
    assert bad_roas.claims[0].status == "metric_mismatch"
    assert "50" in bad_roas.flags
    assert "[NUM?]" in bad_roas.cleaned_text

    # Same metric repeated across sources (profit_week & profit_prev) -> grounded with both fields
    ok_prof = number_guard.verify_text("الربح 500 جنيه.", ev)
    assert ok_prof.claims[0].status == "grounded"
    assert set(ok_prof.claims[0].matched_fields) == {"profit_week", "profit_prev"}


def test_valid_identifiers_and_dates_not_flagged() -> None:
    ev = _sample_evidence()
    text = "On 2025-01-06, adset_9 and g50 under fake/text-gen had profit 1,500 EGP."
    report = number_guard.verify_text(text, ev)
    assert report.cleaned_text == text
    assert report.flags == []
    assert [c.claim.raw_text for c in report.claims] == ["1,500"]


def test_missing_evidence_flags_all_claims() -> None:
    ev = number_guard.build_evidence_index()
    report = number_guard.verify_text("Profit was 100 EGP and ROAS 2.5.", ev)
    assert not report.all_grounded
    assert report.flags == ["100", "2.5"]
    assert all(c.status == "unsupported" for c in report.claims)


def test_arabic_english_mixed_text_and_arabic_indic_digits() -> None:
    ev = _sample_evidence()
    text = "تم تحقيق ربح ١٬٥٠٠ جنيه بنسبة رفض ٣٥٫٤٪ (profit 1,500 EGP) بينما ٩٩٩٩ غير مدعوم."
    report = number_guard.verify_text(text, ev)
    assert report.flags == ["٩٩٩٩"]
    assert "١٬٥٠٠ جنيه" in report.cleaned_text
    assert "٣٥٫٤٪" in report.cleaned_text
    assert "profit 1,500 EGP" in report.cleaned_text
    assert "٩٩٩٩" not in report.cleaned_text
    assert "[NUM?] غير مدعوم" in report.cleaned_text


def test_structured_diagnosis_preserves_json_and_prob() -> None:
    ev = _sample_evidence()
    payload = {
        "causes_ranked": [
            {
                "cause_id": "courier_delay_refusal",
                "prob": 0.55,
                "evidence_ar": "معدل الرفض 35.4% مقابل رقم مختلق 99999.",
            }
        ],
        "recommendation_ar": "الربح 1,500 جنيه حسب المحرك.",
    }
    audited, report = number_guard.audit_structured(payload, ev, role="diagnostician")
    assert audited["causes_ranked"][0]["prob"] == 0.55
    assert audited["causes_ranked"][0]["cause_id"] == "courier_delay_refusal"
    assert "35.4%" in audited["causes_ranked"][0]["evidence_ar"]
    assert "[NUM?]" in audited["causes_ranked"][0]["evidence_ar"]
    assert "99999" in report.flags
    assert audited["recommendation_ar"] == "الربح 1,500 جنيه حسب المحرك."


def test_run_agent_step_structured_json_and_malformed_json() -> None:
    os.environ["GATEWAY_FAKE_ONLY"] = "1"
    reset_gateway()
    state = {"summary": {"profit_week": 1500, "reject_rate": 0.354}}
    tools = [{"profit_week": 1500, "reject_rate": 0.354}]

    fake_json = json.dumps(
        {
            "causes_ranked": [
                {"cause_id": "courier_delay_refusal", "prob": 0.72, "evidence_ar": "الرفض 35.4% مع ادعاء 8888"}
            ],
            "recommendation_ar": "راجع الكاش والربح 1500.",
        },
        ensure_ascii=False,
    )
    fake_res = CompletionResult(
        content=fake_json,
        model="fake/text-gen",
        tokens={"in": 10, "out": 20, "cached": 0},
        cost_usd=0.0,
        cached=False,
        replay_id="r1",
    )
    with patch("gateway.client.Gateway.complete", return_value=fake_res):
        out, trace = run_agent_step("diagnostician", "why?", state, tools, "t1", "diagnostician.txt")

    assert isinstance(out["causes_ranked"], list)
    assert out["causes_ranked"][0]["prob"] == 0.72
    assert "35.4%" in out["causes_ranked"][0]["evidence_ar"]
    assert "[NUM?]" in out["causes_ranked"][0]["evidence_ar"]
    assert trace["number_flags"] == ["8888"]
    assert trace["number_grounding"]["counts"]["unsupported"] == 1

    # Malformed JSON must not crash and must still audit numbers safely.
    bad_res = CompletionResult(
        content="{broken json profit 1500 and fake 77777",
        model="fake/text-gen",
        tokens={"in": 5, "out": 8, "cached": 0},
        cost_usd=0.0,
        cached=False,
        replay_id="r2",
    )
    with patch("gateway.client.Gateway.complete", return_value=bad_res):
        out_bad, trace_bad = run_agent_step("diagnostician", "why?", state, tools, "t1", "diagnostician.txt")

    assert "text" in out_bad
    assert "1500" in out_bad["text"]
    assert "[NUM?]" in out_bad["text"]
    assert trace_bad["number_flags"] == ["77777"]


def test_translate_constraints_blocks_hallucinated_numbers_on_happy_path() -> None:
    fake_res = CompletionResult(
        content=json.dumps(
            {
                "max_change_pct": 0.25,
                "min_budget_per_adset": 50000,
                "excluded_ad_sets": ["adset_9"],
                "pinned": {"g1": 999999},
            }
        ),
        model="fake/text-gen",
        tokens={"in": 12, "out": 15, "cached": 0},
        cost_usd=0.0,
        cached=False,
        replay_id="r3",
    )
    with patch("gateway.client.Gateway.complete", return_value=fake_res):
        out = translate_constraints("استبعد adset_9 وخلي التغيير 25%", state={})

    assert out["max_change_pct"] == 0.25
    assert out["excluded_ad_sets"] == ["adset_9"]
    assert "min_budget_per_adset" not in out
    assert out["pinned"] == {}


def test_ask_team_s_mode_falls_back_when_causes_empty() -> None:
    reset_gateway()
    fake_res = CompletionResult(
        content="تحليل عام بدون JSON",
        model="fake/text-gen",
        tokens={"in": 10, "out": 10, "cached": 0},
        cost_usd=0.0,
        cached=False,
        replay_id="r4",
    )
    state = {"summary": {"profit_week": 500, "profit_prev": 2000, "reject_rate": 0.5}}
    with patch("gateway.client.Gateway.complete", return_value=fake_res):
        diag = ask_team("تشخيص cause", state, mode="s", tenant_id="store1")

    assert diag["mode"] == "s"
    assert len(diag["causes_ranked"]) >= 1
    assert diag["recommendation_ar"]


def test_creative_preserves_offers_and_reports_grounding() -> None:
    fake_res = CompletionResult(
        content=json.dumps(
            {"angles": ["عرض COD بدون مقدم"], "offers": ["خصم 10% للطلب الأول"]},
            ensure_ascii=False,
        ),
        model="fake/text-gen",
        tokens={"in": 8, "out": 12, "cached": 0},
        cost_usd=0.0,
        cached=False,
        replay_id="r5",
    )
    with patch("gateway.client.Gateway.complete", return_value=fake_res):
        res = creative("زاوية creative جديدة", state={})

    assert res["angles"] == ["عرض COD بدون مقدم"]
    assert res["trace"][0]["number_flags"] == ["10%"]
    assert "[NUM?]" in res["offers"][0]


def test_legacy_audit_numbers_backwards_compatible() -> None:
    cleaned, flags = number_guard.audit_numbers("الصرف 100 وجنون 99999", {"100", "0.25"})
    assert "99999" in flags
    assert "100" in cleaned
    assert "[NUM?]" in cleaned


# --- Phase 1.1 Hardening Regression Tests ---


def test_extreme_exponents_no_overflow_and_flagged() -> None:
    ev = _sample_evidence()
    for text, expected in (
        ("Budget 1e999999999 EGP", "1e999999999"),
        ("Rate 1e999999999%", "1e999999999%"),
        ("Tiny 1e-999999999", "1e-999999999"),
        ("Negative -1e999999999", "-1e999999999"),
    ):
        rep = number_guard.verify_text(text, ev)
        assert expected in rep.flags, f"{text!r} -> {rep.flags}"
        assert "[NUM?]" in rep.cleaned_text
        assert rep.claims[0].status == "unsupported"
        assert rep.claims[0].claim.overflow is True


def test_leading_dot_decimals_not_confused_with_integers() -> None:
    # .5 must NEVER match integer 5
    cleaned, flags = number_guard.audit_numbers("val .5", {"5"})
    assert flags == [".5"]
    assert cleaned == "val [NUM?]"

    ev = number_guard.build_evidence_index(tool_results=[{"reject_rate": 0.354}])
    rep_ok = number_guard.verify_text("Reject rate is .354 and -.354.", ev)
    assert rep_ok.claims[0].claim.raw_text == ".354"
    assert rep_ok.claims[0].status == "grounded"
    assert rep_ok.claims[1].claim.raw_text == "-.354"
    assert rep_ok.claims[1].status == "sign_mismatch"


def test_whitespace_before_percent_arabic_percent_and_scale() -> None:
    ev = _sample_evidence()
    rep = number_guard.verify_text(
        "Reject rate 35 % والرفض ٣٥ ٪ و Budget is 100 K EGP.",
        ev,
    )
    assert rep.flags == [], f"Unexpected flags: {rep.flags}"
    assert rep.all_grounded
    assert "35 %" in rep.cleaned_text
    assert "٣٥ ٪" in rep.cleaned_text
    assert "100 K" in rep.cleaned_text


def test_slash_formatted_dates_not_flagged() -> None:
    ev = _sample_evidence()
    text = "تاريخ 2025/01/06 والطلب 06/01/2025 بربح 1,500 جنيه."
    rep = number_guard.verify_text(text, ev)
    assert rep.flags == []
    assert rep.cleaned_text == text
    assert [c.claim.raw_text for c in rep.claims] == ["1,500"]


def test_unknown_identifier_like_tokens_are_flagged() -> None:
    ev = number_guard.build_evidence_index(tool_results=[{"profit_week": 100, "ad_set_id": "g1"}])
    rep = number_guard.verify_text(
        "Known g1 and d0 ok, but fake x99999 g99999 campaign_999 item_99999",
        ev,
    )
    assert rep.flags == ["99999", "99999", "999", "99999"]
    assert "g1" in rep.cleaned_text
    assert "d0" in rep.cleaned_text


def test_untyped_evidence_cannot_ground_named_metric() -> None:
    ev = number_guard.build_evidence_index(tool_results=[{"foo": 0.5, "x": 1500}])
    r1 = number_guard.verify_text("reject rate 50%", ev)
    assert r1.claims[0].status == "metric_mismatch"
    assert r1.flags == ["50%"]

    r2 = number_guard.verify_text("ROAS is 1500", ev)
    assert r2.claims[0].status == "metric_mismatch"
    assert r2.flags == ["1500"]


def test_cross_constraint_hijacking_and_unit_and_type_validation() -> None:
    # 1. "25%" for change_pct must NOT authorize max_discount=0.25 or max_change_pct=25
    ev_chg = number_guard.build_evidence_index(user_message="خلي التغيير 25%")
    cleaned, rep = number_guard.audit_structured(
        {"max_change_pct": 0.25, "max_discount": 0.25},
        ev_chg,
        role="constraint_translator",
    )
    assert cleaned["max_change_pct"] == 0.25
    assert "max_discount" not in cleaned
    assert "max_discount=0.25" in rep.flags

    cleaned_unit, rep_unit = number_guard.audit_structured(
        {"max_change_pct": 25},
        ev_chg,
        role="constraint_translator",
    )
    assert "max_change_pct" not in cleaned_unit
    assert "max_change_pct=25" in rep_unit.flags

    # 2. Unsolicited pinned must NOT inherit tool budget_weekly
    ev_pin = number_guard.build_evidence_index(
        tool_results=[{"budget_weekly": 18000}],
        user_message="استبعد g1",
    )
    cleaned_pin, rep_pin = number_guard.audit_structured(
        {"pinned": {"g1": 18000}},
        ev_pin,
        role="constraint_translator",
    )
    assert cleaned_pin["pinned"] == {}
    assert "pinned.g1=18000" in rep_pin.flags

    # 3. Explicit user pin request IS authorized
    ev_pin_ok = number_guard.build_evidence_index(user_message="ثبت g1 على 18000")
    cleaned_pin_ok, rep_pin_ok = number_guard.audit_structured(
        {"pinned": {"g1": 18000}},
        ev_pin_ok,
        role="constraint_translator",
    )
    assert cleaned_pin_ok["pinned"] == {"g1": 18000}
    assert rep_pin_ok.flags == []

    # 4. Wrong-typed constraint values must be rejected and omitted
    cleaned_types, rep_types = number_guard.audit_structured(
        {"pinned": {"g1": "5000"}, "min_budget_per_adset": True, "max_change_pct": "0.3"},
        ev_chg,
        role="constraint_translator",
    )
    assert cleaned_types["pinned"] == {}
    assert "min_budget_per_adset" not in cleaned_types
    assert "max_change_pct" not in cleaned_types
    assert len(rep_types.flags) == 3


def test_unknown_prose_fields_and_invalid_prob_in_structured_output() -> None:
    ev = _sample_evidence()
    payload = {
        "explanation_ar": "الربح 1,500 جنيه وليس 99999.",
        "nested": {"extra_note": "صرف مختلق 77777"},
        "causes_ranked": [
            {"cause_id": "ok_cause", "prob": 0.6, "evidence_ar": "الطلبات 50"},
            {"cause_id": "too_high", "prob": 99.0, "evidence_ar": "bad"},
            {"cause_id": "negative", "prob": -0.2, "evidence_ar": "bad"},
            {"cause_id": "bool_prob", "prob": True, "evidence_ar": "bad"},
            {"cause_id": "nan_prob", "prob": float("nan"), "evidence_ar": "bad"},
        ],
    }
    audited, rep = number_guard.audit_structured(payload, ev, role="diagnostician")
    assert "1,500" in audited["explanation_ar"]
    assert "[NUM?]" in audited["explanation_ar"]
    assert "99999" in rep.flags
    assert "77777" in rep.flags
    assert [c["cause_id"] for c in audited["causes_ranked"]] == ["ok_cause"]
    assert any("prob=99.0" in f for f in rep.flags)
    assert any("prob=-0.2" in f for f in rep.flags)
    assert any("prob=True" in f for f in rep.flags)
    assert any("prob=nan" in f for f in rep.flags)


def test_mixed_metric_range_rejected() -> None:
    ev = number_guard.build_evidence_index(tool_results=[{"orders": 100, "profit_week": 200}])
    rep = number_guard.verify_text("Range 100-200", ev)
    assert rep.claims[0].status == "metric_mismatch"
    assert rep.flags == ["100-200"]
    assert "[NUM?]" in rep.cleaned_text


def test_arabic_loss_terminology_prevents_positive_profit_match() -> None:
    ev_pos = number_guard.build_evidence_index(tool_results=[{"profit_week": 1500, "cash_collected": 500}])
    r_loss_bad = number_guard.verify_text("خسارة 1500 جنيه", ev_pos)
    assert r_loss_bad.claims[0].claim.is_loss is True
    assert r_loss_bad.claims[0].status == "sign_mismatch"
    assert r_loss_bad.flags == ["1500"]

    r_def_bad = number_guard.verify_text("عجز كاش 500 جنيه", ev_pos)
    assert r_def_bad.claims[0].status == "sign_mismatch"
    assert r_def_bad.flags == ["500"]

    ev_neg = number_guard.build_evidence_index(tool_results=[{"profit_week": -1500, "cash_collected": -500}])
    r_loss_ok = number_guard.verify_text("خسارة 1500 جنيه وعجز كاش 500 جنيه", ev_neg)
    assert r_loss_ok.flags == []
    assert r_loss_ok.all_grounded


def test_compound_ratio_field_does_not_collide_with_orders_or_profit() -> None:
    ev = number_guard.build_evidence_index(tool_results=[{"profit_orders_ratio": 10}])
    rep_orders = number_guard.verify_text("Orders 10", ev)
    assert rep_orders.claims[0].status == "metric_mismatch"
    assert rep_orders.flags == ["10"]

    rep_profit = number_guard.verify_text("Profit 10", ev)
    assert rep_profit.claims[0].status == "metric_mismatch"
    assert rep_profit.flags == ["10"]


def test_nan_and_inf_evidence_safely_ignored() -> None:
    ev = number_guard.build_evidence_index(
        tool_results=[{"profit_week": float("nan"), "spend": float("inf"), "roas": 1.5}]
    )
    assert [e.field_path for e in ev.entries] == ["roas"]


def test_team_fallback_does_not_mix_d0_causes_with_llm_recommendation() -> None:
    reset_gateway()
    state = {"summary": {"profit_week": 500, "profit_prev": 2000, "reject_rate": 0.5}}
    # Diagnostician returns empty causes, analyst returns a conflicting recommendation_ar.
    responses = [
        CompletionResult(
            content=json.dumps({"causes_ranked": [], "recommendation_ar": ""}, ensure_ascii=False),
            model="fake/text-gen",
            tokens={"in": 5, "out": 5, "cached": 0},
            cost_usd=0.0,
            cached=False,
            replay_id="r10",
        ),
        CompletionResult(
            content=json.dumps({"recommendation_ar": "توصية من النموذج بدون أسباب"}, ensure_ascii=False),
            model="fake/text-gen",
            tokens={"in": 5, "out": 5, "cached": 0},
            cost_usd=0.0,
            cached=False,
            replay_id="r11",
        ),
    ]
    with patch("gateway.client.Gateway.complete", side_effect=responses):
        out = ask_team("تشخيص cause", state, mode="s", tenant_id="store1")

    from agents import d0

    expected_d0 = d0.diagnose("تشخيص cause", state)
    assert out["causes_ranked"] == expected_d0["causes_ranked"]
    assert out["recommendation_ar"] == expected_d0["recommendation_ar"]


# --- Phase 1.2 Targeted Cleanup Regression Tests ---


def test_apparel_size_m_not_parsed_as_millions_while_scale_preserved() -> None:
    # Apparel sizes: "10 M" and "10 m" must resolve to 10, NOT 10,000,000.
    ev_size = number_guard.build_evidence_index(tool_results=[{"stock": 10, "revenue": 1500000, "budget": 2000000}])
    r_size = number_guard.verify_text("Size 10 M and 10 m remaining.", ev_size)
    assert [c.claim.raw_text for c in r_size.claims] == ["10", "10"]
    assert [str(c.claim.value) for c in r_size.claims] == ["10", "10"]
    assert r_size.flags == []
    assert r_size.all_grounded

    # Even when 10,000,000 exists in evidence, "Size 10 M" must NOT match it.
    ev_ten_m = number_guard.build_evidence_index(tool_results=[{"stock": 99, "budget": 10000000}])
    r_no_match = number_guard.verify_text("Size 10 M", ev_ten_m)
    assert [str(c.claim.value) for c in r_no_match.claims] == ["10"]
    assert r_no_match.flags == ["10"]

    r_stock = number_guard.verify_text("مخزون 10 M قطعة", ev_size)
    assert r_stock.claims[0].claim.raw_text == "10"
    assert str(r_stock.claims[0].claim.value) == "10"
    assert r_stock.claims[0].status == "grounded"
    assert r_stock.flags == []

    # Legitimate million-scale suffixes must still work.
    r_scale = number_guard.verify_text(
        "Revenue 1.5 M EGP and budget 2M and budget 2 M.",
        ev_size,
    )
    assert r_scale.flags == []
    assert [str(c.claim.value) for c in r_scale.claims] == ["1500000.0", "2000000", "2000000"]


def test_arabic_loss_longer_distance_and_negation() -> None:
    ev_pos = number_guard.build_evidence_index(tool_results=[{"profit_week": 1500}])
    ev_neg = number_guard.build_evidence_index(tool_results=[{"profit_week": -1500}])

    # Longer contextual distance (>16 chars) still detected as loss.
    long_loss = "خسارة صافية كبيرة هذا الأسبوع بلغت 1500 جنيه"
    r_bad = number_guard.verify_text(long_loss, ev_pos)
    assert r_bad.claims[0].claim.is_loss is True
    assert r_bad.claims[0].status == "sign_mismatch"
    assert r_bad.flags == ["1500"]

    r_ok = number_guard.verify_text(long_loss, ev_neg)
    assert r_ok.claims[0].claim.is_loss is True
    assert r_ok.claims[0].status == "grounded"
    assert r_ok.flags == []

    # Negated loss expressions must NOT be treated as actual loss.
    r_neg1 = number_guard.verify_text("بدون خسارة ربح 1500 جنيه", ev_pos)
    assert r_neg1.claims[0].claim.is_loss is False
    assert r_neg1.claims[0].status == "grounded"
    assert r_neg1.flags == []

    r_neg2 = number_guard.verify_text("لا توجد خسارة، الربح 1500 جنيه", ev_pos)
    assert r_neg2.claims[0].claim.is_loss is False
    assert r_neg2.claims[0].status == "grounded"
    assert r_neg2.flags == []

    r_neg3 = number_guard.verify_text("Profit 1500 with no loss.", ev_pos)
    assert r_neg3.claims[0].claim.is_loss is False
    assert r_neg3.flags == []


def test_min_budget_does_not_authorize_pinned_or_max_budget() -> None:
    ev_min = number_guard.build_evidence_index(user_message="الحد الأدنى للميزانية 5000")
    cleaned, rep = number_guard.audit_structured(
        {
            "min_budget_per_adset": 5000,
            "max_budget_per_adset": 5000,
            "pinned": {"g1": 5000},
        },
        ev_min,
        role="constraint_translator",
    )
    assert cleaned["min_budget_per_adset"] == 5000
    assert "max_budget_per_adset" not in cleaned
    assert cleaned["pinned"] == {}
    assert "max_budget_per_adset=5000" in rep.flags
    assert "pinned.g1=5000" in rep.flags

    # Explicit pin must NOT authorize min_budget_per_adset either.
    ev_pin = number_guard.build_evidence_index(user_message="ثبت g1 على 18000")
    cleaned2, rep2 = number_guard.audit_structured(
        {"pinned": {"g1": 18000}, "min_budget_per_adset": 18000},
        ev_pin,
        role="constraint_translator",
    )
    assert cleaned2["pinned"] == {"g1": 18000}
    assert "min_budget_per_adset" not in cleaned2
    assert "min_budget_per_adset=18000" in rep2.flags


def test_untyped_evidence_range_rejected() -> None:
    ev_untyped = number_guard.build_evidence_index(tool_results=[{"a": 100, "b": 200}])
    rep = number_guard.verify_text("Range 100-200", ev_untyped)
    assert rep.claims[0].status == "metric_mismatch"
    assert rep.flags == ["100-200"]
    assert "[NUM?]" in rep.cleaned_text

    # Typed shared metric range still grounds cleanly.
    ev_typed = number_guard.build_evidence_index(tool_results=[{"profit_prev": 1500, "profit_week": 2000}])
    rep_ok = number_guard.verify_text("Profit 1500-2000", ev_typed)
    assert rep_ok.claims[0].status == "grounded"
    assert rep_ok.flags == []



# --- Phase 1.3 Diagnostic Tests (added strictly for verification; no fixes applied) ---


def test_diagnostic_a_we_made_2_m_without_financial_context() -> None:
    """Test A: 'we made 2 M' has no apparel/size cue and no currency/metric cue.

    Expected: either interpreted conservatively without falsely dropping a
    legitimate million-scale revenue claim when evidence is revenue=2,000,000.
    This diagnostic asserts million-scale interpretation (2000000) to reveal
    whether the Phase 1.2 size-M safeguard suppresses '2 M' down to '2'.
    """
    ev = number_guard.build_evidence_index(tool_results=[{"revenue": 2000000}])
    rep = number_guard.verify_text("we made 2 M", ev)
    assert rep.claims, f"Expected a numeric claim for 'we made 2 M', got {rep}"
    assert str(rep.claims[0].claim.value) == "2000000", (
        f"Got value={rep.claims[0].claim.value!r}, raw={rep.claims[0].claim.raw_text!r}, "
        f"status={rep.claims[0].status!r}, metric={rep.claims[0].claim.inferred_metric!r}"
    )
    assert rep.claims[0].status == "grounded"
    assert rep.flags == []


def test_diagnostic_b_double_negation_arabic_loss() -> None:
    """Test B: 'لم نتجنب خسارة 500' means 'we did NOT avoid a loss of 500'.

    Expected: double negation yields an ACTUAL loss (is_loss=True), so
    positive profit_week=+500 must be flagged as sign_mismatch, and
    negative profit_week=-500 must be grounded.
    """
    ev_pos = number_guard.build_evidence_index(tool_results=[{"profit_week": 500}])
    rep_pos = number_guard.verify_text("لم نتجنب خسارة 500", ev_pos)
    assert rep_pos.claims, f"Expected a numeric claim, got {rep_pos}"
    assert rep_pos.claims[0].claim.is_loss is True, (
        f"Expected is_loss=True for double negation 'لم نتجنب خسارة 500', "
        f"got is_loss={rep_pos.claims[0].claim.is_loss!r}, status={rep_pos.claims[0].status!r}"
    )
    assert rep_pos.claims[0].status == "sign_mismatch"
    assert rep_pos.flags == ["500"]

    ev_neg = number_guard.build_evidence_index(tool_results=[{"profit_week": -500}])
    rep_neg = number_guard.verify_text("لم نتجنب خسارة 500", ev_neg)
    assert rep_neg.claims[0].claim.is_loss is True
    assert rep_neg.claims[0].status == "grounded"
    assert rep_neg.flags == []


# --- Final Number Grounding Regression Variants (Fix A & Fix B) ---


def test_fix_b_negated_loss_avoidance_variants() -> None:
    ev_pos = number_guard.build_evidence_index(tool_results=[{"profit_week": 500}])
    ev_neg = number_guard.build_evidence_index(tool_results=[{"profit_week": -500}])

    # Double negation = actual loss occurred -> sign_mismatch vs +500, grounded vs -500
    actual_loss_phrases = (
        "لم نتجنب خسارة 500",
        "لم نتجنب الخسارة 500",
        "did not avoid loss of 500",
        "we didn't avoid a loss of 500",
        "we failed to prevent a loss of 500",
    )
    for phrase in actual_loss_phrases:
        r_pos = number_guard.verify_text(phrase, ev_pos)
        assert r_pos.claims[0].claim.is_loss is True, f"{phrase!r} -> {r_pos.claims[0]}"
        assert r_pos.claims[0].status == "sign_mismatch", f"{phrase!r} -> {r_pos.claims[0]}"
        assert r_pos.flags == ["500"]

        r_neg = number_guard.verify_text(phrase, ev_neg)
        assert r_neg.claims[0].claim.is_loss is True, f"{phrase!r} -> {r_neg.claims[0]}"
        assert r_neg.claims[0].status == "grounded", f"{phrase!r} -> {r_neg.claims[0]}"
        assert r_neg.flags == []

    # Arabic cash deficit double negation against cash_collected evidence.
    ev_cash_pos = number_guard.build_evidence_index(tool_results=[{"cash_collected": 500}])
    ev_cash_neg = number_guard.build_evidence_index(tool_results=[{"cash_collected": -500}])
    r_def_pos = number_guard.verify_text("لم نمنع عجز 500", ev_cash_pos)
    assert r_def_pos.claims[0].claim.is_loss is True
    assert r_def_pos.claims[0].status == "sign_mismatch"
    assert r_def_pos.flags == ["500"]
    r_def_neg = number_guard.verify_text("لم نمنع عجز 500", ev_cash_neg)
    assert r_def_neg.claims[0].claim.is_loss is True
    assert r_def_neg.claims[0].status == "grounded"
    assert r_def_neg.flags == []

    # Genuinely negated loss = NO loss -> grounded against +500
    no_loss_phrases = (
        "بدون خسارة 500",
        "دون خسارة ربح 500",
        "avoided loss of 500, profit 500",
        "no loss, profit 500",
    )
    for phrase in no_loss_phrases:
        r = number_guard.verify_text(phrase, ev_pos)
        assert all(not c.claim.is_loss for c in r.claims), f"{phrase!r} -> {r.claims}"
        assert r.flags == [], f"{phrase!r} -> {r.flags}"


def test_fix_a_spaced_m_business_size_and_ambiguous_variants() -> None:
    ev_biz = number_guard.build_evidence_index(
        tool_results=[{"revenue": 2000000, "profit_week": 3000000, "stock": 10}]
    )
    ev_sales = number_guard.build_evidence_index(tool_results=[{"revenue": 1500000}])

    # Financial / business context -> millions
    r_made = number_guard.verify_text("we made 2 M", ev_biz)
    assert str(r_made.claims[0].claim.value) == "2000000"
    assert r_made.claims[0].status == "grounded"
    assert r_made.flags == []

    r_rev = number_guard.verify_text("Revenue was 3 M", number_guard.build_evidence_index([{"revenue": 3000000}]))
    assert str(r_rev.claims[0].claim.value) == "3000000"
    assert r_rev.claims[0].status == "grounded"
    assert r_rev.flags == []

    r_sales = number_guard.verify_text("sales reached 1.5 M", ev_sales)
    assert str(r_sales.claims[0].claim.value) == "1500000.0"
    assert r_sales.claims[0].status == "grounded"
    assert r_sales.flags == []

    # Arabic business verb -> millions
    r_ar = number_guard.verify_text("حققنا 2 M إيرادات", ev_biz)
    assert str(r_ar.claims[0].claim.value) == "2000000"
    assert r_ar.claims[0].status == "grounded"

    # Negative case: business scale claim must NOT match plain 2
    ev_two = number_guard.build_evidence_index(tool_results=[{"revenue": 2}])
    r_wrong = number_guard.verify_text("we made 2 M", ev_two)
    assert r_wrong.claims[0].status == "unsupported"
    assert r_wrong.flags == ["2 M"]

    # Size / stock context -> plain count, never millions
    ev_size = number_guard.build_evidence_index(tool_results=[{"stock": 10, "revenue": 10000000}])
    r_size = number_guard.verify_text("stock 10 M units", ev_size)
    assert str(r_size.claims[0].claim.value) == "10"
    assert r_size.claims[0].status == "grounded"
    assert r_size.flags == []

    # Ambiguous spaced M (no size cue, no business/financial cue, no currency) -> flagged!
    r_amb1 = number_guard.verify_text("entry 2 M", ev_biz)
    assert r_amb1.claims[0].claim.ambiguous_scale is True
    assert r_amb1.claims[0].status == "unsupported"
    assert r_amb1.flags == ["2 M"]
    assert "[NUM?]" in r_amb1.cleaned_text

    r_amb2 = number_guard.verify_text("item 10 M", ev_size)
    assert r_amb2.claims[0].claim.ambiguous_scale is True
    assert r_amb2.claims[0].status == "unsupported"
    assert r_amb2.flags == ["10 M"]
