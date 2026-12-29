"""Unit tests for history-derived metrics_summary and MOCK diagnosis evaluation."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from agents import eval_diagnosis
from agents.tools.or_tools import metrics_summary, metrics_summary_with_notes
from gateway.client import CompletionResult


def test_metrics_summary_hand_calculated_from_latest_history_week() -> None:
    state = {
        "history": [
            # Earlier week (must NOT be aggregated with latest week)
            {
                "week_start": "2025-01-06",
                "spend": 999.0,
                "revenue": 9999.0,
                "delivered": 90,
                "refused": 10,
            },
            # Latest week: spend = 400 + 600 = 1000, rev = 1500 + 500 = 2000
            # roas = 2000 / 1000 = 2.0
            # delivered = 12 + 4 = 16, refused = 4 + 0 = 4 -> reject_rate = 4 / 20 = 0.2
            {
                "week_start": "2025-01-13",
                "spend": 400.0,
                "revenue": 1500.0,
                "delivered": 12,
                "refused": 4,
            },
            {
                "week_start": "2025-01-13",
                "spend": 600.0,
                "revenue": 500.0,
                "delivered": 4,
                "refused": 0,
            },
        ]
    }
    out, notes = metrics_summary_with_notes(state)
    assert out["spend"] == 1000.0
    assert out["roas"] == 2.0
    assert out["reject_rate"] == 0.2
    # Cannot be derived reliably from history alone -> must stay None with reasons.
    assert out["profit_week"] is None
    assert out["profit_prev"] is None
    assert out["cash_collected"] is None
    assert "profit_week" in notes
    assert "profit_prev" in notes
    assert "cash_collected" in notes


def test_metrics_summary_preserves_existing_summary_and_weekly_values() -> None:
    state_summary = {
        "summary": {
            "profit_week": 1234.0,
            "profit_prev": 1000.0,
            "reject_rate": 0.15,
            "spend": 500.0,
            "roas": 3.2,
            "cash_collected": 900.0,
        },
        "history": [
            {"week_start": "2025-01-13", "spend": 9999.0, "revenue": 100.0, "delivered": 1, "refused": 9}
        ],
    }
    assert metrics_summary(state_summary) == state_summary["summary"]

    state_weekly = {
        "weekly_totals": [
            {"profit": 555.0, "reject_rate": 0.22, "spend": 800.0, "roas": 1.75, "cash": 400.0}
        ],
        "history": [],
    }
    out = metrics_summary(state_weekly)
    assert out["profit_week"] == 555.0
    assert out["reject_rate"] == 0.22
    assert out["spend"] == 800.0
    assert out["roas"] == 1.75
    assert out["cash_collected"] == 400.0
    assert out["profit_prev"] is None


def test_metrics_summary_missing_data_and_zero_denominators() -> None:
    out_empty, notes_empty = metrics_summary_with_notes({})
    assert all(v is None for v in out_empty.values())
    assert set(notes_empty.keys()) == set(out_empty.keys())

    # Zero spend -> roas is None; zero delivered + refused -> reject_rate is None.
    state_zero = {
        "history": [
            {"week_start": "2025-01-13", "spend": 0.0, "revenue": 500.0, "delivered": 0, "refused": 0}
        ]
    }
    out_zero, notes_zero = metrics_summary_with_notes(state_zero)
    assert out_zero["spend"] == 0.0
    assert out_zero["roas"] is None
    assert "zero" in notes_zero["roas"]
    assert out_zero["reject_rate"] is None
    assert "zero" in notes_zero["reject_rate"]

    # Non-finite and boolean values ignored safely.
    state_bad = {
        "summary": {"spend": float("nan"), "roas": True},
        "history": [
            {"week_start": "2025-01-13", "spend": float("inf"), "revenue": 100.0, "delivered": 5}
        ],
    }
    out_bad, notes_bad = metrics_summary_with_notes(state_bad)
    assert out_bad["spend"] is None
    assert out_bad["roas"] is None
    assert out_bad["reject_rate"] is None
    assert "incomplete" in notes_bad["reject_rate"]


def test_loads_only_known_causes_and_refuses_sealed_path() -> None:
    known = eval_diagnosis.load_known_causes()
    ids = {c["id"] for c in known}
    assert ids == {
        "creative_fatigue",
        "courier_delay_refusal",
        "competitor_discount",
        "size_stockout_pressure",
        "tracking_break",
        "price_change",
    }
    for cid in ids:
        assert cid in eval_diagnosis.LOCKED_SNAPSHOT_WEEKS
    with pytest.raises(ValueError, match="sealed"):
        eval_diagnosis.load_known_causes(Path("sim/causes_sealed.json"))


def test_locked_snapshot_weeks_lie_within_active_windows() -> None:
    for cause in eval_diagnosis.load_known_causes():
        cid = cause["id"]
        sp = cause["sim_params"]
        week = eval_diagnosis.LOCKED_SNAPSHOT_WEEKS[cid]
        assert int(sp["start_week"]) <= week <= int(sp["end_week"])


def test_no_cause_control_sentinel_activates_zero_causes() -> None:
    from sim.causes import causes_by_id, load_all_causes

    all_causes = causes_by_id(load_all_causes())
    active = [all_causes[cid] for cid in [eval_diagnosis.CONTROL_SENTINEL_CAUSE_ID] if cid in all_causes]
    assert active == []


def test_d0_proxy_mapping_excludes_coarse_symptoms() -> None:
    assert eval_diagnosis.map_d0_proxy_ids(["reject_rate_up"]) == ["courier_delay_refusal"]
    assert eval_diagnosis.map_d0_proxy_ids(["profit_drop", "low_roas", "cash_pressure", "unknown"]) == []
    assert eval_diagnosis.map_d0_proxy_ids(["profit_drop", "reject_rate_up"]) == ["courier_delay_refusal"]


def test_output_path_rejects_repo_internal_paths() -> None:
    repo_target = eval_diagnosis.ROOT / "eval_out.json"
    with pytest.raises(ValueError, match="inside repository"):
        eval_diagnosis.validate_output_path(repo_target)
    assert eval_diagnosis.validate_output_path(Path("/tmp/cod_eval_test.json")) == Path("/tmp/cod_eval_test.json").resolve()


def test_mock_evaluation_labels_and_null_real_usage_and_s_not_evaluable() -> None:
    report = eval_diagnosis.run_mock_evaluation(seeds=[42], modes=["d0", "s", "s_plus"])
    assert report["execution_mode"] == "MOCK"
    assert report["is_mock"] is True
    assert report["provider"] == "fake/text-gen"
    assert report["real_tokens"] is None
    assert report["real_cost_usd"] is None
    assert report["mock_limitations"]

    # D0 is evaluated separately with strict exact IDs & proxy map.
    d0_m = report["metrics_by_mode"]["d0"]
    assert d0_m["accuracy_status"] == "EVALUABLE_D0_RULES"
    assert d0_m["strict_exact_id"]["hit_at_1"] == 0.0  # taxonomy mismatch honestly reported
    assert d0_m["real_tokens"] is None
    assert d0_m["real_cost_usd"] is None

    # S and S+ accuracy MUST be NOT_EVALUABLE_IN_MOCK (null, never 0.0).
    for mode in ("s", "s_plus"):
        mm = report["metrics_by_mode"][mode]
        assert mm["accuracy_status"] == "NOT_EVALUABLE_IN_MOCK"
        assert mm["strict_exact_id"] is None
        assert mm["documented_proxy_map"] is None
        assert mm["control_false_positive_rate"] is None
        assert mm["real_tokens"] is None
        assert mm["real_cost_usd"] is None
        assert mm["mock_diagnostics"]["token_source"] == "MOCK_ESTIMATE"

    # All three modes receive identical snapshot_hash for each case/seed.
    hashes_by_case: dict[str, set[str]] = {}
    for row in report["per_case_runs"]:
        hashes_by_case.setdefault(row["case_id"], set()).add(row["snapshot_hash"])
    assert all(len(hs) == 1 for hs in hashes_by_case.values())


def test_critic_reject_parse_fail_and_exception_accounting() -> None:
    state = {"history": [{"week_start": "2025-01-13", "spend": 100.0, "revenue": 150.0, "delivered": 8, "refused": 2}]}
    responses = [
        CompletionResult(
            content=json.dumps({"causes_ranked": [{"cause_id": "creative_fatigue", "prob": 0.7, "evidence_ar": "test"}], "recommendation_ar": "ok"}),
            model="fake/text-gen", tokens={"in": 5, "out": 5, "cached": 0}, cost_usd=0.0, cached=False, replay_id="e1",
        ),
        CompletionResult(
            content=json.dumps({"recommendation_ar": "ok"}),
            model="fake/text-gen", tokens={"in": 5, "out": 5, "cached": 0}, cost_usd=0.0, cached=False, replay_id="e2",
        ),
        CompletionResult(
            content="not json",
            model="fake/text-gen", tokens={"in": 5, "out": 5, "cached": 0}, cost_usd=0.0, cached=False, replay_id="e3",
        ),
    ]
    with patch("gateway.client.Gateway.complete", side_effect=responses):
        row, err = eval_diagnosis._run_one("s_plus", "creative_fatigue", ["creative_fatigue"], 42, 8, state, "لماذا انخفض الربح؟")
    assert err is None
    assert row["critic_executed"] is True
    assert row["critic_rejected"] is True
    assert row["critic_invalid_response"] is True
    assert row["fallback_reason"] == "critic_invalid_response"

    # Simulated exception stays in denominator.
    with patch("agents.ask_team", side_effect=RuntimeError("boom")):
        row_err, err_obj = eval_diagnosis._run_one("s", "creative_fatigue", ["creative_fatigue"], 42, 8, state, "لماذا انخفض الربح؟")
    assert err_obj is not None and err_obj["error_type"] == "RuntimeError"
    summary = eval_diagnosis._summarize_mode("s", [row_err])
    assert summary["runs_total"] == 1
    assert summary["exception_rate"] == 1.0


def test_metrics_summary_refusal_rate_alias_and_bool_guard() -> None:
    # Explicit refusal_rate alias works when reject_rate is absent or invalid (None/bool/NaN).
    out_summary = metrics_summary({"summary": {"reject_rate": None, "refusal_rate": 0.37}})
    assert out_summary["reject_rate"] == 0.37

    out_bool = metrics_summary({"summary": {"reject_rate": True, "refusal_rate": 0.41}})
    assert out_bool["reject_rate"] == 0.41

    out_nan = metrics_summary({"weekly_totals": [{"reject_rate": float("nan"), "refusal_rate": 0.29}]})
    assert out_nan["reject_rate"] == 0.29

    # Valid reject_rate takes precedence over refusal_rate.
    out_pref = metrics_summary({"summary": {"reject_rate": 0.12, "refusal_rate": 0.55}})
    assert out_pref["reject_rate"] == 0.12

    # Invalid refusal_rate falls back cleanly to history-derived reject_rate.
    out_hist = metrics_summary(
        {
            "summary": {"refusal_rate": True},
            "history": [{"week_start": "2025-01-13", "delivered": 6, "refused": 4}],
        }
    )
    assert out_hist["reject_rate"] == 0.4


def test_mock_report_includes_taxonomy_warning_without_disabling_evaluation() -> None:
    # Verify statically that agents/eval_diagnosis.py neither imports nor calls load_sealed_causes.
    tree = ast.parse(Path(eval_diagnosis.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert all(alias.name != "load_sealed_causes" for alias in node.names)
        elif isinstance(node, ast.Import):
            assert all(alias.name != "load_sealed_causes" for alias in node.names)
        elif isinstance(node, ast.Name):
            assert node.id != "load_sealed_causes"
        elif isinstance(node, ast.Attribute):
            assert node.attr != "load_sealed_causes"

    report = eval_diagnosis.run_mock_evaluation(seeds=[42], modes=["d0"])
    assert report["execution_mode"] == "MOCK"
    assert report["d0_diagnosis_labels"] == [
        "reject_rate_up",
        "profit_drop",
        "low_roas",
        "cash_pressure",
        "unknown",
    ]
    warning = report["taxonomy_warning"]
    assert warning["strict_status"] == "not_comparable_without_validated_mapping"
    assert "different" in warning["reason"]
    # Reproducible known-cause evaluation remains active (not replaced by smoke-only output).
    assert report["metrics_by_mode"]["d0"]["accuracy_status"] == "EVALUABLE_D0_RULES"
    assert report["metrics_by_mode"]["d0"]["runs_total"] == 7
