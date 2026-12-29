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


def test_metrics_summary_negative_spend_and_negative_profit() -> None:
    out, notes = metrics_summary_with_notes(
        {
            "summary": {"profit_week": -500.0, "profit_prev": -100.0},
            "history": [
                {"week_start": "2025-01-13", "spend": -250.0, "revenue": 100.0, "delivered": 4, "refused": 1}
            ],
        }
    )
    assert out["profit_week"] == -500.0
    assert out["profit_prev"] == -100.0
    assert out["spend"] == -250.0
    assert out["roas"] is None
    assert "negative" in notes["roas"]


def test_eval_reports_escalation_taxonomy_kb_halting_and_replay_ids(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    from kb import reload_index

    pb_file = tmp_path / "playbooks.json"
    pb_file.write_text(
        json.dumps(
            [
                {
                    "doc_id": "pb_refusal",
                    "kind": "checklist",
                    "title": "Refusal Checklist",
                    "text": "لماذا انخفض الربح هذا الأسبوع؟ فحص الرفض والمقاسات.",
                    "source_ref": "internal-test-fixture",
                    "license": "internal",
                    "status": "approved",
                    "version": "1.0.0",
                    "approved_by": "synthetic-test-reviewer",
                    "approved_at": "2026-01-01T00:00:00Z",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("COD_KB_PLAYBOOKS_DIR", str(tmp_path))
    monkeypatch.setenv("COD_KB_ENABLED", "0")
    reload_index()

    # L0 low-severity state -> triage skips LLM, no false parse_empty fallback.
    st_l0 = {"summary": {"profit_week": 1000.0, "profit_prev": 1000.0, "roas": 2.0, "reject_rate": 0.1}}
    row_l0, err_l0 = eval_diagnosis._run_one(
        "auto", "__no_cause_control__", [], 42, 6, st_l0, "سؤال بسيط", execution_mode="mock", auto_escalate=True, kb_enabled=False
    )
    assert err_l0 is None
    assert row_l0["escalation_level"] == "L0"
    assert row_l0["fallback_reason"] is None
    assert row_l0["llm_steps_executed"] == 0
    assert row_l0["kb_enabled"] is False

    # L2 severe drop with KB enabled + unapproved cause rejected by taxonomy + real replay_id propagated.
    st_l2 = {"summary": {"profit_week": 200.0, "profit_prev": 1000.0, "roas": 2.0, "reject_rate": 0.1}}
    resp_diag = CompletionResult(
        content=json.dumps(
            {"causes_ranked": [{"cause_id": "invented_x", "prob": 0.9, "evidence_ar": "bad"}], "recommendation_ar": "r1"}
        ),
        model="fake/text-gen", tokens={"in": 10, "out": 12, "cached": 0}, cost_usd=0.0, cached=False, replay_id="rep-d1",
    )
    resp_an = CompletionResult(
        content=json.dumps({"recommendation_ar": "تحليل"}),
        model="fake/text-gen", tokens={"in": 11, "out": 8, "cached": 0}, cost_usd=0.0, cached=False, replay_id="rep-a1",
    )
    with patch("gateway.client.Gateway.complete", side_effect=[resp_diag, resp_an]):
        row_l2, err_l2 = eval_diagnosis._run_one(
            "auto", "creative_fatigue", ["creative_fatigue"], 42, 8, st_l2,
            "لماذا انخفض الربح هذا الأسبوع؟", execution_mode="mock", auto_escalate=True, kb_enabled=True,
        )
    assert err_l2 is None
    assert os.environ["COD_KB_ENABLED"] == "0"  # restored cleanly
    assert row_l2["escalation_level"] == "L2"
    assert row_l2["rejected_cause_ids"] == ["invented_x"]
    assert row_l2["is_unknown_prediction"] is True
    assert row_l2["kb_enabled"] is True
    assert row_l2["kb_hits"] >= 1
    assert row_l2["kb_chars"] > 0
    assert row_l2["replay_ids"] == ["rep-d1", "rep-a1"]

    summary = eval_diagnosis._summarize_mode("auto", [row_l0, row_l2], execution_mode="mock")
    assert summary["escalation_summary"]["counts"]["L0"] == 1
    assert summary["escalation_summary"]["counts"]["L2"] == 1
    assert summary["taxonomy_summary"]["rejected_cause_ids_count"] == 1
    assert summary["taxonomy_summary"]["taxonomy_compliance_rate"] == 0.5
    assert summary["taxonomy_summary"]["taxonomy_compliance_status"] == "APPLICABLE_ROOT_CAUSE_MODE"
    assert summary["kb_summary"]["kb_enabled"] is True
    assert summary["kb_summary"]["kb_hits_total"] >= 1
    assert summary["missing_replay_id_rate"] == 0.0
    assert summary["halting_summary"]["halting_early_stop_rate"] == 0.0


def test_real_mode_fails_closed_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "DEEPSEEK_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GATEWAY_MODELS", "gpt-4o-mini")
    monkeypatch.delenv("GATEWAY_FAKE_ONLY", raising=False)

    with pytest.raises(RuntimeError, match="GATEWAY_MODE=real"):
        eval_diagnosis.run_evaluation(execution_mode="real", seeds=[42], modes=["s"])


def test_replay_mode_fails_closed_on_missing_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_REPLAY_DIR", str(tmp_path))
    monkeypatch.setenv("GATEWAY_LEDGER_DIR", str(tmp_path / "ledger"))
    st = {"summary": {"profit_week": 1000.0, "profit_prev": 1000.0, "roas": 1.0, "reject_rate": 0.1}}
    row, err = eval_diagnosis._run_one(
        "s", "creative_fatigue", ["creative_fatigue"], 42, 8, st, "تشخيص cause", execution_mode="replay"
    )
    assert err is not None
    assert "No replay fixture found" in err["error_message"]
    assert row["error"] is not None
    summary = eval_diagnosis._summarize_mode("s", [row], execution_mode="replay")
    assert summary["exception_rate"] == 1.0
    assert summary["real_cost_usd"] == 0.0


def test_real_mode_records_provider_tokens_and_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-placeholder")
    monkeypatch.setenv("GATEWAY_MODELS", "gpt-4o-mini")
    st = {"summary": {"profit_week": 500.0, "profit_prev": 1000.0, "roas": 1.0, "reject_rate": 0.2}}
    r1 = CompletionResult(
        content=json.dumps(
            {"causes_ranked": [{"cause_id": "creative_fatigue", "prob": 0.65, "evidence_ar": "x"}], "recommendation_ar": "r"}
        ),
        model="gpt-4o-mini", tokens={"in": 120, "out": 40, "cached": 10}, cost_usd=0.0012, cached=False, replay_id="rl-1",
    )
    r2 = CompletionResult(
        content=json.dumps({"recommendation_ar": "analysis"}),
        model="gpt-4o-mini", tokens={"in": 150, "out": 50, "cached": 0}, cost_usd=0.0015, cached=False, replay_id="rl-2",
    )
    with patch("gateway.client.Gateway.complete", side_effect=[r1, r2]):
        row, err = eval_diagnosis._run_one(
            "s", "creative_fatigue", ["creative_fatigue"], 42, 8, st, "تشخيص cause", execution_mode="real"
        )
    assert err is None
    assert row["tokens_actual"] == {"in": 270, "out": 90, "cached": 10}
    assert row["cost_usd_actual"] == pytest.approx(0.0027)
    assert row["replay_ids"] == ["rl-1", "rl-2"]

    summary = eval_diagnosis._summarize_mode("s", [row], execution_mode="real")
    assert summary["accuracy_status"] == "EVALUABLE_REAL"
    assert summary["strict_exact_id"]["hit_at_1"] == 1.0
    assert summary["real_tokens"] == {"token_source": "PROVIDER", "in": 270, "out": 90, "cached": 10}
    assert summary["real_cost_usd"] == pytest.approx(0.0027)
    assert summary["mock_diagnostics"] is None


def test_d0_symptom_labels_disjoint_from_approved_root_cause_taxonomy() -> None:
    from agents import taxonomy

    d0_symptoms = set(eval_diagnosis.D0_DIAGNOSIS_LABELS) - {taxonomy.UNKNOWN_CAUSE_ID}
    assert d0_symptoms == set(taxonomy.D0_SYMPTOM_SIGNALS)
    assert d0_symptoms.isdisjoint(taxonomy.APPROVED_ROOT_CAUSE_IDS)
    assert eval_diagnosis.validate_proxy_cause_map(eval_diagnosis.D0_PROXY_CAUSE_MAP) == []


@pytest.mark.parametrize(
    ("bad_map", "expected_fragment"),
    [
        ({"reject_rate_up": "stock_out"}, "not an approved root-cause ID"),
        ({"reject_rate_up": "low_roas"}, "cannot be a symptom label"),
        ({"reject_rate_up": "unknown"}, "cannot be 'unknown'"),
        ({"creative_fatigue": "creative_fatigue"}, "Invalid symptom key"),
        ({"unknown": "courier_delay_refusal"}, "'unknown' must map to None"),
        ({"low_roas": 123}, "Invalid target"),
    ],
)
def test_invalid_proxy_cause_mappings_are_rejected(bad_map: dict, expected_fragment: str) -> None:
    errs = eval_diagnosis.validate_proxy_cause_map(bad_map)
    assert any(expected_fragment in e for e in errs), errs
    with pytest.raises(ValueError, match="Invalid D0 proxy cause map"):
        eval_diagnosis.map_d0_proxy_ids(["reject_rate_up"], proxy_map=bad_map)


def test_case_snapshot_exposes_profit_and_cash(monkeypatch: pytest.MonkeyPatch) -> None:
    from agents.tools.or_tools import plan_week

    monkeypatch.setenv("COD_ENGINE_ESTIMATE_FAST", "1")
    state = eval_diagnosis.build_case_snapshot(eval_diagnosis.CONTROL_CASE_ID, 42, 6)
    metrics, notes = metrics_summary_with_notes(state)
    assert notes == {}
    assert metrics["cash_collected"] == pytest.approx(state["cash_available"], abs=0.01)
    assert plan_week(state, engine="a")["allocations"]


def test_d0_taxonomy_summary_separates_symptoms_from_root_causes(monkeypatch: pytest.MonkeyPatch) -> None:
    build = eval_diagnosis.build_case_snapshot

    def with_symptom(*args):
        state = build(*args)
        state["summary"]["reject_rate"] = 0.5
        return state

    monkeypatch.setattr(eval_diagnosis, "build_case_snapshot", with_symptom)
    report = eval_diagnosis.run_mock_evaluation(seeds=[42], modes=["d0"])
    d0_m = report["metrics_by_mode"]["d0"]
    assert d0_m["prediction_kind"] == "symptom_signals_only"
    assert d0_m["strict_exact_id"]["hit_at_1"] == 0.0
    assert d0_m["control_symptom_alarm_rate"] == 1.0

    tax = d0_m["taxonomy_summary"]
    assert tax["symptom_signal_runs_rate"] == 1.0
    assert tax["approved_root_cause_runs_rate"] == 0.0
    assert tax["unapproved_prediction_runs_rate"] == 0.0
    assert tax["symptom_labels_excluded_from_root_causes_count"] >= d0_m["runs_total"]
    # Symptom-only outputs are not applicable for root-cause compliance (None, not 0.0).
    assert tax["taxonomy_compliance_rate"] is None
    assert tax["taxonomy_compliance_status"] == "NOT_APPLICABLE_SYMPTOM_SIGNALS_ONLY"

    # Per-case runs never place symptom labels inside approved_root_cause_ids.
    for row in report["per_case_runs"]:
        assert row["approved_root_cause_ids"] == []
        assert row["symptom_signal_ids"]


def test_global_budget_tracker_cumulative_stopping_and_validation() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        eval_diagnosis.run_evaluation(execution_mode="mock", seeds=[42], modes=["s"], max_cost_usd=-0.1)
    with pytest.raises(ValueError, match="non-negative"):
        eval_diagnosis.run_evaluation(execution_mode="mock", seeds=[42], modes=["s"], max_tokens=-1)
    with pytest.raises(ValueError, match="non-negative"):
        eval_diagnosis.run_evaluation(execution_mode="mock", seeds=[42], modes=["s"], max_tokens=True)  # type: ignore[arg-type]

    # Cumulative cost cap stops scheduling before the next run could exceed max_cost_usd.
    tracker = eval_diagnosis.EvalBudgetTracker(max_cost_usd=0.05, reserve_cost_usd=0.02)
    assert tracker.can_schedule(uses_llm=True) is True
    tracker.record(cost_usd=0.02, tokens=100)
    assert tracker.can_schedule(uses_llm=True) is True
    tracker.record(cost_usd=0.02, tokens=100)
    # Remaining $0.01 < $0.02 reserve -> stops early before scheduling!
    assert tracker.can_schedule(uses_llm=True) is False
    assert tracker.stopped_early is True
    assert "max_cost_usd" in str(tracker.stop_reason)

    # Gateway halting error (max_tokens=1) stops the outer loop immediately without running remaining cases.
    report_halt = eval_diagnosis.run_evaluation(
        execution_mode="mock",
        seeds=[42],
        modes=["s"],
        max_tokens=1,
    )
    bs_halt = report_halt["budget_summary"]
    assert bs_halt["stopped_early"] is True
    assert "gateway halting" in str(bs_halt["stop_reason"]).lower()
    assert bs_halt["executed_runs"] == 1
    assert bs_halt["skipped_runs"] == 6
    assert len(report_halt["per_case_runs"]) == 1

    # Cumulative token cap across cases stops via preflight reserve before case 2 could overshoot.
    fake_ask = {
        "question": "q",
        "causes_ranked": [{"cause_id": "creative_fatigue", "prob": 0.7, "evidence_ar": "x"}],
        "recommendation_ar": "r",
        "numbers_from_code": {},
        "agent_trace": [{"role": "diagnostician", "step": "llm", "tokens_in": 300, "tokens_out": 50, "tokens_cached": 0, "cost_usd": 0.0, "replay_id": "b1"}],
        "tokens": {"in": 300, "out": 50, "cached": 0},
        "cost_usd": 0.0,
        "mode": "s",
    }
    with patch("agents.ask_team", return_value=fake_ask):
        report_cum = eval_diagnosis.run_evaluation(
            execution_mode="mock",
            seeds=[42],
            modes=["s"],
            max_tokens=500,
        )
    bs_cum = report_cum["budget_summary"]
    assert bs_cum["stopped_early"] is True
    assert bs_cum["executed_runs"] == 1
    assert bs_cum["skipped_runs"] == 6
    assert bs_cum["spent_tokens"] == 350
    assert bs_cum["remaining_tokens"] == 150
    assert bs_cum["limitations"]
    assert len(report_cum["per_case_runs"]) == 1


def test_global_budget_clamps_per_gateway_limits_without_loosening(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_MAX_COST_USD", "0.25")
    monkeypatch.setenv("GATEWAY_MAX_TOKENS", "5000")
    monkeypatch.setenv("GATEWAY_MAX_TENANT_COST_USD", "0.20")

    # Remaining global budget tighter than gateway defaults -> clamps down.
    tight = eval_diagnosis.EvalBudgetTracker(max_cost_usd=0.10, max_tokens=1200)
    tight.record(cost_usd=0.04, tokens=200)
    env_tight = eval_diagnosis._env_for_execution_mode("mock", None, budget=tight)
    assert float(env_tight["GATEWAY_MAX_COST_USD"]) == pytest.approx(0.06)
    assert float(env_tight["GATEWAY_MAX_TENANT_COST_USD"]) == pytest.approx(0.06)
    assert int(env_tight["GATEWAY_MAX_TOKENS"]) == 1000

    # Remaining global budget looser than gateway defaults -> preserves tighter gateway caps.
    loose = eval_diagnosis.EvalBudgetTracker(max_cost_usd=5.0, max_tokens=90_000)
    env_loose = eval_diagnosis._env_for_execution_mode("mock", None, budget=loose)
    assert float(env_loose["GATEWAY_MAX_COST_USD"]) == pytest.approx(0.25)
    assert float(env_loose["GATEWAY_MAX_TENANT_COST_USD"]) == pytest.approx(0.20)
    assert int(env_loose["GATEWAY_MAX_TOKENS"]) == 5000


def test_replay_env_consistency_across_real_replay_and_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    from gateway.config import GatewayConfig

    # Inherited shell pollution: both GATEWAY_REPLAY=1 and GATEWAY_FAKE_ONLY=1 set!
    monkeypatch.setenv("GATEWAY_REPLAY", "1")
    monkeypatch.setenv("GATEWAY_FAKE_ONLY", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-placeholder")
    monkeypatch.setenv("GATEWAY_MODELS", "gpt-4o-mini")

    # Real mode MUST disable replay_mode and fake_only regardless of inherited shell vars.
    with eval_diagnosis._temp_env(eval_diagnosis._env_for_execution_mode("real", None)):
        cfg_real = GatewayConfig.from_env()
        assert cfg_real.replay_mode is False
        assert cfg_real.fake_only is False
        assert cfg_real.enable_replay is True

    # Replay mode MUST enable replay_mode and disable fake_only.
    monkeypatch.setenv("GATEWAY_REPLAY", "0")
    with eval_diagnosis._temp_env(eval_diagnosis._env_for_execution_mode("replay", None)):
        cfg_replay = GatewayConfig.from_env()
        assert cfg_replay.replay_mode is True
        assert cfg_replay.fake_only is False
        assert cfg_replay.enable_replay is True

    # Mock mode MUST enable fake_only and disable replay_mode even if GATEWAY_REPLAY=1 was set.
    monkeypatch.setenv("GATEWAY_REPLAY", "1")
    with eval_diagnosis._temp_env(eval_diagnosis._env_for_execution_mode("mock", None)):
        cfg_mock = GatewayConfig.from_env()
        assert cfg_mock.fake_only is True
        assert cfg_mock.replay_mode is False


def test_latency_metrics_recorded_for_success_and_failure() -> None:
    state = {"history": [{"week_start": "2025-01-13", "spend": 100.0, "revenue": 150.0, "delivered": 8, "refused": 2}]}
    row_ok, err_ok = eval_diagnosis._run_one("d0", "creative_fatigue", ["creative_fatigue"], 42, 8, state, "تشخيص")
    assert err_ok is None
    assert isinstance(row_ok["latency_ms"], float) and row_ok["latency_ms"] >= 0.0

    with patch("agents.ask_team", side_effect=RuntimeError("boom")):
        row_err, err_obj = eval_diagnosis._run_one("s", "creative_fatigue", ["creative_fatigue"], 42, 8, state, "تشخيص")
    assert err_obj is not None
    assert isinstance(row_err["latency_ms"], float) and row_err["latency_ms"] >= 0.0
    assert err_obj["latency_ms"] == row_err["latency_ms"]

    summary_d0 = eval_diagnosis._summarize_mode("d0", [row_ok], execution_mode="mock")
    summary_s = eval_diagnosis._summarize_mode("s", [row_err], execution_mode="mock")
    assert isinstance(summary_d0["avg_latency_ms"], float) and summary_d0["avg_latency_ms"] >= 0.0
    assert isinstance(summary_s["avg_latency_ms"], float) and summary_s["avg_latency_ms"] >= 0.0

    report = eval_diagnosis.run_mock_evaluation(seeds=[42], modes=["d0"])
    assert isinstance(report["avg_latency_ms"], float) and report["avg_latency_ms"] >= 0.0
    assert isinstance(report["total_duration_s"], float) and report["total_duration_s"] >= 0.0
    assert report["budget_summary"]["stopped_early"] is False
    assert report["budget_summary"]["skipped_runs"] == 0


def test_diagnosis_evaluator_loads_known_causes_and_withholds_invalid_scores(capsys) -> None:
    report = eval_diagnosis.build_report()
    assert "creative_fatigue" in report["known_root_cause_ids"]
    assert report["d0_diagnosis_level"] == "symptom"
    assert report["evaluation"]["root_cause_accuracy"]["status"] == "NOT_EVALUABLE"
    assert report["evaluation"]["root_cause_accuracy"]["value"] is None
    assert report["evaluation"]["symptom_accuracy"]["value"] is None
    assert report["sealed_data_access"] == "NOT_ACCESSED"

    assert eval_diagnosis.main(["--seeds", "42", "--modes", "d0", "--out", "/tmp/cod_eval_contract_smoke.json"]) == 0
    output = capsys.readouterr().out
    assert '"status": "NOT_EVALUABLE"' in output
    assert '"value": null' in output
