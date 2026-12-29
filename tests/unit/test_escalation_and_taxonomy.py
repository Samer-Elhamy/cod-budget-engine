"""Unit tests for fixed diagnosis taxonomy and conditional agent escalation (Step 3)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from agents import ask_team, orchestrator, taxonomy, trigger
from agents.eval_diagnosis import load_known_causes
from gateway.client import CompletionResult, reset_gateway
from kb import reload_index


def _llm_result(payload: dict, replay_id: str) -> CompletionResult:
    return CompletionResult(
        content=json.dumps(payload, ensure_ascii=False),
        model="fake/text-gen",
        tokens={"in": 12, "out": 18, "cached": 0},
        cost_usd=0.001,
        cached=False,
        replay_id=replay_id,
    )


def test_fixed_taxonomy_matches_known_causes_plus_unknown() -> None:
    expected = {c["id"] for c in load_known_causes()}
    assert taxonomy.APPROVED_ROOT_CAUSE_IDS == expected
    assert len(taxonomy.APPROVED_ROOT_CAUSE_IDS) == 6
    assert taxonomy.ALLOWED_FINAL_CAUSE_IDS == expected | {"unknown"}
    # D0 symptom labels must NOT be accepted as final root causes.
    for symptom in ("reject_rate_up", "profit_drop", "low_roas", "cash_pressure"):
        assert symptom in taxonomy.D0_SYMPTOM_SIGNALS
        assert symptom not in taxonomy.ALLOWED_FINAL_CAUSE_IDS


def test_taxonomy_module_never_references_sealed_causes() -> None:
    src = Path(taxonomy.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert all(alias.name != "load_sealed_causes" for alias in node.names)
        elif isinstance(node, ast.Name):
            assert node.id != "load_sealed_causes"
        elif isinstance(node, ast.Attribute):
            assert node.attr != "load_sealed_causes"


def test_enforce_fixed_taxonomy_rejects_invented_and_symptom_ids() -> None:
    raw = [
        {"cause_id": "stock_out", "prob": 0.9, "evidence_ar": "invented"},
        {"cause_id": "reject_rate_up", "prob": 0.8, "evidence_ar": "symptom"},
        {"cause_id": "creative_fatigue", "prob": 0.65, "evidence_ar": "valid"},
        {"cause_id": "price_change", "prob": 1.5, "evidence_ar": "bad prob"},
    ]
    accepted, rejected = taxonomy.enforce_fixed_taxonomy(raw)
    assert accepted == [{"cause_id": "creative_fatigue", "prob": 0.65, "evidence_ar": "valid"}]
    assert rejected == ["stock_out", "reject_rate_up", "price_change"]
    # Taxonomy must remain immutable.
    assert "stock_out" not in taxonomy.ALLOWED_FINAL_CAUSE_IDS


def test_unapproved_llm_causes_fall_back_to_explicit_unknown() -> None:
    reset_gateway()
    state = {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 1.0}}
    invented_resp = _llm_result(
        {
            "causes_ranked": [
                {"cause_id": "stock_out", "prob": 0.9, "evidence_ar": "سبب مختلق"},
                {"cause_id": "brand_new_cause", "prob": 0.7, "evidence_ar": "سبب آخر"},
            ],
            "recommendation_ar": "راجع المخزون.",
        },
        "tax-unk-1",
    )
    with patch("gateway.client.Gateway.complete", return_value=invented_resp):
        out = ask_team("ليه الأداء متغير؟", state, mode="s", tenant_id="t1", auto_escalate=True)

    assert [c["cause_id"] for c in out["causes_ranked"]] == ["unknown"]
    assert out["agent_trace"][0]["rejected_cause_ids"] == ["stock_out", "brand_new_cause"]
    assert out["agent_trace"][1]["rejected_cause_ids"] == ["stock_out", "brand_new_cause"]


def test_l0_skips_agents_for_unfamiliar_low_severity_case() -> None:
    reset_gateway()
    with patch("gateway.client.Gateway.complete") as mock_llm:
        out = ask_team(
            "سؤال غير مألوف بدون أي مؤشرات خطر",
            {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 2.0, "reject_rate": 0.1}},
            auto_escalate=True,
            tenant_id="t1",
        )
    mock_llm.assert_not_called()
    assert out["mode"] == "d0"
    assert out["tokens"] == {"in": 0, "out": 0, "cached": 0}
    assert out["cost_usd"] == 0.0
    assert out["causes_ranked"][0]["cause_id"] == "unknown"
    assert out["agent_trace"][0]["escalation_level"] == "L0"
    assert out["agent_trace"][0]["agents_planned"] == []
    assert "low_severity_no_signal" in out["agent_trace"][0]["triage_reasons"]


def test_l0_predefined_kb_hit_skips_agents(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pb_file = tmp_path / "playbooks.json"
    pb_file.write_text(
        json.dumps(
            [
                {
                    "doc_id": "pb_roas_check",
                    "kind": "checklist",
                    "title": "فحص انخفاض العائد الإعلاني",
                    "text": "دليل إرشادي لفحص العائد الإعلاني ROAS عند وجود إشارة ضعف.",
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
    monkeypatch.setenv("COD_KB_ENABLED", "1")
    monkeypatch.setenv("COD_KB_PLAYBOOKS_DIR", str(tmp_path))
    reload_index()

    reset_gateway()
    state = {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 1.0, "reject_rate": 0.1}}
    with patch("gateway.client.Gateway.complete") as mock_llm:
        out = ask_team("فحص العائد الإعلاني ROAS", state, auto_escalate=True, tenant_id="t1")

    mock_llm.assert_not_called()
    assert out["tokens"] == {"in": 0, "out": 0, "cached": 0}
    assert out["cost_usd"] == 0.0
    assert out["agent_trace"][0]["escalation_level"] == "L0"
    assert out["agent_trace"][0]["matched_source"] == "rules+kb"
    assert out["agent_trace"][0]["kb_doc_ids"] == ["pb_roas_check"]
    # Symptom signal preserved in trace, NOT emitted as a final root cause.
    assert out["causes_ranked"][0]["cause_id"] == "unknown"
    assert any(s["cause_id"] == "low_roas" for s in out["agent_trace"][0]["diagnostic_signals"])


def test_escalation_levels_l1_l2_l3(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COD_KB_ENABLED", "0")
    assert orchestrator.pipeline_for_level("L0") == ()
    assert orchestrator.pipeline_for_level("L1") == ("diagnostician",)
    assert orchestrator.pipeline_for_level("L2") == ("diagnostician", "analyst")
    assert orchestrator.pipeline_for_level("L3") == ("diagnostician", "analyst", "critic")

    # L1: single non-severe signal, no KB hit -> diagnostician only (1 LLM call)
    reset_gateway()
    state_l1 = {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 1.0, "reject_rate": 0.1}}
    r1 = _llm_result(
        {"causes_ranked": [{"cause_id": "creative_fatigue", "prob": 0.6, "evidence_ar": "ضعف"}], "recommendation_ar": "راجع الكريتيف"},
        "esc-l1",
    )
    with patch("gateway.client.Gateway.complete", return_value=r1) as m1:
        out_l1 = ask_team("ليه العائد ضعيف؟", state_l1, auto_escalate=True, tenant_id="t1")
    assert m1.call_count == 1
    assert out_l1["agent_trace"][0]["escalation_level"] == "L1"
    assert [t["role"] for t in out_l1["agent_trace"][1:]] == ["diagnostician"]
    assert out_l1["causes_ranked"][0]["cause_id"] == "creative_fatigue"

    # L2: worsening negative profit (-100 -> -500) -> diagnostician + analyst (2 LLM calls)
    reset_gateway()
    state_l2 = {"summary": {"profit_week": -500, "profit_prev": -100, "roas": 2.0, "reject_rate": 0.1}}
    r2_diag = _llm_result(
        {"causes_ranked": [{"cause_id": "price_change", "prob": 0.6, "evidence_ar": "خسارة"}], "recommendation_ar": "تحقق من السعر"},
        "esc-l2-1",
    )
    r2_an = _llm_result({"recommendation_ar": "تحليل معمّق للسعر"}, "esc-l2-2")
    with patch("gateway.client.Gateway.complete", side_effect=[r2_diag, r2_an]) as m2:
        out_l2 = ask_team("ليه الخسارة زادت؟", state_l2, auto_escalate=True, tenant_id="t1")
    assert m2.call_count == 2
    assert out_l2["agent_trace"][0]["escalation_level"] == "L2"
    assert "severe_profit_drop" in out_l2["agent_trace"][0]["triage_reasons"]
    assert [t["role"] for t in out_l2["agent_trace"][1:]] == ["diagnostician", "analyst"]

    # L3: validator violation -> diagnostician + analyst + critic (3 LLM calls)
    reset_gateway()
    state_l3 = {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 2.0}}
    r3_diag = _llm_result(
        {"causes_ranked": [{"cause_id": "tracking_break", "prob": 0.65, "evidence_ar": "تتبع"}], "recommendation_ar": "افحص البكسل"},
        "esc-l3-1",
    )
    r3_an = _llm_result({"recommendation_ar": "تحليل الإسناد"}, "esc-l3-2")
    r3_cr = _llm_result({"ok": True, "issues": []}, "esc-l3-3")
    with patch("gateway.client.Gateway.complete", side_effect=[r3_diag, r3_an, r3_cr]) as m3:
        out_l3 = ask_team(
            "ليه المدقق رفض الخطة؟",
            state_l3,
            auto_escalate=True,
            decision={"validator_violations": [{"code": "CASH_FLOOR"}]},
            tenant_id="t1",
        )
    assert m3.call_count == 3
    assert out_l3["agent_trace"][0]["escalation_level"] == "L3"
    assert out_l3["mode"] == "s_plus"
    assert [t["role"] for t in out_l3["agent_trace"][1:]] == ["diagnostician", "analyst", "critic"]


def test_trigger_worsening_negative_profit_fixed() -> None:
    assert trigger.should_run(None, {"summary": {"profit_week": -500, "profit_prev": -100}}) is True
    assert trigger.should_run(None, {"summary": {"profit_week": -120, "profit_prev": -100}}) is True
    assert trigger.should_run(None, {"summary": {"profit_week": -50, "profit_prev": 0}}) is True
    assert trigger.should_run(None, {"summary": {"profit_week": -105, "profit_prev": -100}}) is True
    assert trigger.should_run(None, {"summary": {"profit_week": -50, "profit_prev": -100}}) is False
    assert trigger.should_run(None, {"summary": {"profit_week": True, "profit_prev": -100}}) is False


def test_early_halting_updates_consensus_after_each_agent() -> None:
    reset_gateway()
    # Non-severe state (mild 10% dip, no anomaly, no validator violation) allows early halting.
    state = {"summary": {"profit_week": 900, "profit_prev": 1000, "roas": 1.0, "reject_rate": 0.2}}
    high_conf_diag = _llm_result(
        {
            "causes_ranked": [
                {"cause_id": "courier_delay_refusal", "prob": 0.85, "evidence_ar": "رفض مرتفع"},
            ],
            "recommendation_ar": "راجع شركة الشحن",
        },
        "halt-1",
    )
    with patch("gateway.client.Gateway.complete", return_value=high_conf_diag) as mock_llm:
        out = ask_team("ليه الرفض ارتفع؟", state, mode="s_plus", tenant_id="t1")

    # Diagnostician hit consensus 0.85 >= 0.75 -> analyst & critic skipped early!
    assert mock_llm.call_count == 1
    assert len(out["agent_trace"]) == 1
    assert out["agent_trace"][0]["halting_stopped_early"] is True
    assert out["agent_trace"][0]["halting_confidence"] >= 0.75
    assert out["causes_ranked"][0]["cause_id"] == "courier_delay_refusal"


def test_explicit_modes_backward_compatible() -> None:
    reset_gateway()
    state = {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 2.0, "reject_rate": 0.1}}
    r_d0 = ask_team("فحص عام", state, mode="d0")
    assert r_d0["mode"] == "d0"
    assert r_d0["tokens"] == {"in": 0, "out": 0, "cached": 0}
    assert r_d0["agent_trace"][0]["agent"] == "d0"

    r_diag = _llm_result(
        {"causes_ranked": [{"cause_id": "creative_fatigue", "prob": 0.6, "evidence_ar": "هبوط"}], "recommendation_ar": "تحديث الكريتيف"},
        "bc-1",
    )
    r_an = _llm_result({"recommendation_ar": "تحليل البيانات"}, "bc-2")
    with patch("gateway.client.Gateway.complete", side_effect=[r_diag, r_an]) as mock_s:
        r_s = ask_team("ليه؟", state, mode="s", tenant_id="t1")
    assert mock_s.call_count == 2
    assert r_s["mode"] == "s"
    assert [t["role"] for t in r_s["agent_trace"]] == ["diagnostician", "analyst"]


# --- Adversarial Review Fix Regressions (6 HIGH/MEDIUM Findings) ---


def test_engine_validator_structure_escalates_to_l3() -> None:
    base_state = {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 2.0}}
    for dec in (
        {"validator": {"passed": False, "violations": [{"code": "CASH_FLOOR"}]}},
        {"validator": {"passed": False, "violations": []}},
        {"validator": {"passed": True, "violations": [{"code": "WARN"}]}},
        {"validator_violations": [{"code": "LEGACY"}]},
    ):
        assert trigger.has_validator_failure(dec) is True
        assert trigger.should_run(dec, base_state) is True
        match = taxonomy.match_predefined_case("ليه الخطة مرفوضة؟", base_state)
        triage = taxonomy.classify_escalation("ليه الخطة مرفوضة؟", base_state, match, decision=dec)
        assert triage["level"] == "L3"
        assert "validator_violation" in triage["reasons"]

    # Passed validator with empty violations does NOT trigger.
    ok_dec = {"validator": {"passed": True, "violations": []}}
    assert trigger.has_validator_failure(ok_dec) is False
    assert trigger.should_run(ok_dec, base_state) is False


def test_material_negative_profit_without_prev_escalates() -> None:
    st_severe = {"summary": {"profit_week": -50000, "roas": 2.0, "reject_rate": 0.1}}
    assert trigger.should_run(None, st_severe) is True
    match = taxonomy.match_predefined_case("ليه بنخسر؟", st_severe)
    triage = taxonomy.classify_escalation("ليه بنخسر؟", st_severe, match)
    assert triage["level"] == "L2"
    assert "material_negative_profit" in triage["reasons"]

    # Small negative rounding noise without profit_prev stays L0.
    st_tiny = {"summary": {"profit_week": -10, "roas": 2.0, "reject_rate": 0.1}}
    assert trigger.should_run(None, st_tiny) is False
    match_t = taxonomy.match_predefined_case("ملخص", st_tiny)
    assert taxonomy.classify_escalation("ملخص", st_tiny, match_t)["level"] == "L0"


def test_early_halting_never_skips_required_agents_on_l3_or_severe_cases() -> None:
    high_conf_diag = _llm_result(
        {"causes_ranked": [{"cause_id": "creative_fatigue", "prob": 0.95, "evidence_ar": "واضح"}], "recommendation_ar": "r1"},
        "nh-1",
    )
    analyst_res = _llm_result({"recommendation_ar": "تحليل كامل"}, "nh-2")
    critic_res = _llm_result({"ok": True, "issues": []}, "nh-3")

    # 1. L3 validator violation (engine shape) -> all 3 agents MUST run including critic.
    reset_gateway()
    with patch("gateway.client.Gateway.complete", side_effect=[high_conf_diag, analyst_res, critic_res]) as m1:
        out1 = ask_team(
            "validator failed",
            {"summary": {"profit_week": -500, "profit_prev": 1000}},
            auto_escalate=True,
            decision={"validator": {"passed": False, "violations": [{"code": "CASH_FLOOR"}]}},
            tenant_id="t1",
        )
    assert m1.call_count == 3
    assert [t["role"] for t in out1["agent_trace"]] == ["triage", "diagnostician", "analyst", "critic"]
    assert all(not t.get("halting_stopped_early") for t in out1["agent_trace"])

    # 2. L2 severe profit drop -> both diagnostician and analyst MUST run.
    reset_gateway()
    with patch("gateway.client.Gateway.complete", side_effect=[high_conf_diag, analyst_res]) as m2:
        out2 = ask_team(
            "profit dropped",
            {"summary": {"profit_week": 200, "profit_prev": 1000, "roas": 2.0, "reject_rate": 0.1}},
            auto_escalate=True,
            tenant_id="t1",
        )
    assert m2.call_count == 2
    assert [t["role"] for t in out2["agent_trace"]] == ["triage", "diagnostician", "analyst"]

    # 3. Anomaly in explicit mode="s_plus" -> critic MUST run.
    reset_gateway()
    with patch("gateway.client.Gateway.complete", side_effect=[high_conf_diag, analyst_res, critic_res]) as m3:
        out3 = ask_team(
            "anomaly",
            {"summary": {"profit_week": 1000, "profit_prev": 1000, "anomalies": ["roas_spike"]}},
            mode="s_plus",
            tenant_id="t1",
        )
    assert m3.call_count == 3
    assert [t["role"] for t in out3["agent_trace"]] == ["diagnostician", "analyst", "critic"]


def test_history_validator_failed_signal_escalates_to_l3() -> None:
    state = {
        "summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 2.0},
        "history": [{"week_start": "2025-01-13", "validator_failed": True}],
    }
    match = taxonomy.match_predefined_case("ليه الخطة فشلت؟", state)
    triage = taxonomy.classify_escalation("ليه الخطة فشلت؟", state, match)
    assert triage["level"] == "L3"
    assert "history_validator_failed" in triage["reasons"]


def test_kb_match_never_downgrades_catastrophic_roas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pb.json").write_text(
        json.dumps(
            [
                {
                    "doc_id": "pb_zero_roas",
                    "kind": "checklist",
                    "title": "ROAS",
                    "text": "فحص العائد الإعلاني ROAS صفر",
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
    monkeypatch.setenv("COD_KB_ENABLED", "1")
    monkeypatch.setenv("COD_KB_PLAYBOOKS_DIR", str(tmp_path))
    reload_index()

    state = {"summary": {"spend": 50000, "roas": 0.0, "reject_rate": 0.1}}
    match = taxonomy.match_predefined_case("فحص العائد الإعلاني ROAS صفر", state)
    assert match["kb_hits"] == 1
    triage = taxonomy.classify_escalation("فحص العائد الإعلاني ROAS صفر", state, match)
    assert triage["level"] == "L2"
    assert "catastrophic_roas" in triage["reasons"]
    assert "kb_match" in triage["reasons"]


def test_invalid_analyst_cause_preserves_valid_diagnostician_cause() -> None:
    reset_gateway()
    diag_ok = _llm_result(
        {"causes_ranked": [{"cause_id": "creative_fatigue", "prob": 0.6, "evidence_ar": "valid"}], "recommendation_ar": "d"},
        "ov-1",
    )
    analyst_bad = _llm_result(
        {"causes_ranked": [{"cause_id": "invented_by_analyst", "prob": 0.5, "evidence_ar": "bad"}], "recommendation_ar": "a"},
        "ov-2",
    )
    with patch("gateway.client.Gateway.complete", side_effect=[diag_ok, analyst_bad]):
        out = ask_team(
            "drop",
            {"summary": {"profit_week": 500, "profit_prev": 1000}},
            auto_escalate=True,
            tenant_id="t1",
        )

    assert [c["cause_id"] for c in out["causes_ranked"]] == ["creative_fatigue"]
    assert out["agent_trace"][0]["rejected_cause_ids"] == ["invented_by_analyst"]
    assert out["agent_trace"][2]["rejected_cause_ids"] == ["invented_by_analyst"]


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("profit_week", float("nan")),
        ("profit_week", float("inf")),
        ("profit_week", float("-inf")),
        ("profit_prev", float("nan")),
        ("profit_prev", float("inf")),
        ("profit_prev", float("-inf")),
        ("roas", float("nan")),
        ("roas", float("inf")),
        ("roas", float("-inf")),
    ],
)
def test_non_finite_kpi_values_escalate_as_anomaly_never_l0(field: str, bad_value: float) -> None:
    summary = {"profit_week": 1000, "profit_prev": 1000, "roas": 2.0, "reject_rate": 0.1}
    summary[field] = bad_value
    state = {"summary": summary}

    assert trigger.non_finite_kpis(summary) == [field]
    assert trigger.should_run(None, state) is True

    match = taxonomy.match_predefined_case("ليه المؤشرات غير واضحة؟", state)
    triage = taxonomy.classify_escalation("ليه المؤشرات غير واضحة؟", state, match)
    assert triage["level"] == "L3"
    assert "anomaly" in triage["reasons"]
    assert "non_finite_kpi" in triage["reasons"]
    assert triage["non_finite_kpis"] == [field]

    # End-to-end auto_escalate=True runs all 3 agents (no early halt) even with high diagnostician prob.
    reset_gateway()
    diag = _llm_result(
        {"causes_ranked": [{"cause_id": "tracking_break", "prob": 0.95, "evidence_ar": "بيانات"}], "recommendation_ar": "d"},
        f"nf-{field}-1",
    )
    analyst = _llm_result({"recommendation_ar": "تحليل البيانات"}, f"nf-{field}-2")
    critic = _llm_result({"ok": True, "issues": []}, f"nf-{field}-3")
    with patch("gateway.client.Gateway.complete", side_effect=[diag, analyst, critic]) as mock_llm:
        out = ask_team("ليه المؤشرات غير واضحة؟", state, auto_escalate=True, tenant_id="t1")
    assert mock_llm.call_count == 3
    assert [t["role"] for t in out["agent_trace"]] == ["triage", "diagnostician", "analyst", "critic"]


def test_non_finite_raw_summary_not_masked_by_valid_history() -> None:
    state = {
        "summary": {"profit_week": float("nan"), "roas": float("inf")},
        "history": [
            {"week_start": "2025-01-13", "spend": 1000.0, "revenue": 2500.0, "delivered": 9, "refused": 1}
        ],
    }
    match = taxonomy.match_predefined_case("فحص", state)
    triage = taxonomy.classify_escalation("فحص", state, match)
    assert triage["level"] == "L3"
    assert set(triage["non_finite_kpis"]) == {"profit_week", "roas"}


def _write_synthetic_kb_doc(tmp_path: Path, doc_id: str, kind: str, title: str, text: str) -> None:
    (tmp_path / f"{doc_id}.json").write_text(
        json.dumps(
            [
                {
                    "doc_id": doc_id,
                    "kind": kind,
                    "title": title,
                    "text": text,
                    "source_ref": "synthetic://unit-test/kb-l0-routing",
                    "license": "CC0-1.0",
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


@pytest.mark.parametrize("kind", ["glossary", "guideline"])
def test_glossary_and_guideline_do_not_downgrade_l1_to_l0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    assert taxonomy.L0_ELIGIBLE_KB_KINDS == frozenset({"playbook", "checklist"})
    doc_id = f"syn_{kind}_roas"
    _write_synthetic_kb_doc(tmp_path, doc_id, kind, "تعريف العائد الإعلاني ROAS", "مرجع عام لمفهوم ROAS.")
    monkeypatch.setenv("COD_KB_ENABLED", "1")
    monkeypatch.setenv("COD_KB_PLAYBOOKS_DIR", str(tmp_path))
    reload_index()

    reset_gateway()
    state = {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 1.0, "reject_rate": 0.1}}
    diag_resp = _llm_result(
        {"causes_ranked": [{"cause_id": "creative_fatigue", "prob": 0.6, "evidence_ar": "ضعف"}], "recommendation_ar": "مراجعة"},
        f"kb-non-l0-{kind}",
    )
    with patch("gateway.client.Gateway.complete", return_value=diag_resp) as mock_llm:
        out = ask_team("تعريف العائد الإعلاني ROAS", state, auto_escalate=True, tenant_id="t1")

    assert mock_llm.call_count == 1
    triage_trace = out["agent_trace"][0]
    assert triage_trace["escalation_level"] == "L1"
    assert triage_trace["kb_doc_ids"] == [doc_id]
    assert triage_trace["kb_kinds"] == [kind]
    assert triage_trace["l0_eligible_kb_doc_ids"] == []
    assert "kb_match" in triage_trace["triage_reasons"]
    assert "kb_l0_eligible" not in triage_trace["triage_reasons"]


@pytest.mark.parametrize("kind", ["checklist", "playbook"])
def test_checklist_and_playbook_remain_l0_eligible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    doc_id = f"syn_{kind}_roas"
    _write_synthetic_kb_doc(tmp_path, doc_id, kind, "فحص العائد الإعلاني ROAS", "إجراء معتمد لفحص ROAS.")
    monkeypatch.setenv("COD_KB_ENABLED", "1")
    monkeypatch.setenv("COD_KB_PLAYBOOKS_DIR", str(tmp_path))
    reload_index()

    reset_gateway()
    state = {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 1.0, "reject_rate": 0.1}}
    with patch("gateway.client.Gateway.complete") as mock_llm:
        out = ask_team("فحص العائد الإعلاني ROAS", state, auto_escalate=True, tenant_id="t1")

    mock_llm.assert_not_called()
    triage_trace = out["agent_trace"][0]
    assert triage_trace["escalation_level"] == "L0"
    assert triage_trace["kb_doc_ids"] == [doc_id]
    assert triage_trace["kb_kinds"] == [kind]
    assert triage_trace["l0_eligible_kb_doc_ids"] == [doc_id]
    assert "kb_l0_eligible" in triage_trace["triage_reasons"]


@pytest.mark.parametrize("kind", ["glossary", "guideline", "checklist", "playbook"])
def test_kb_kinds_never_downgrade_l2_or_l3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    doc_id = f"syn_sev_{kind}"
    _write_synthetic_kb_doc(tmp_path, doc_id, kind, "فحص العائد الإعلاني ROAS", "مرجع ROAS.")
    monkeypatch.setenv("COD_KB_ENABLED", "1")
    monkeypatch.setenv("COD_KB_PLAYBOOKS_DIR", str(tmp_path))
    reload_index()

    match = taxonomy.match_predefined_case("فحص العائد الإعلاني ROAS", {"summary": {"spend": 50000, "roas": 0.0}})
    assert match["kb_hits"] == 1
    triage_l2 = taxonomy.classify_escalation(
        "فحص العائد الإعلاني ROAS", {"summary": {"spend": 50000, "roas": 0.0}}, match
    )
    assert triage_l2["level"] == "L2"

    triage_l3 = taxonomy.classify_escalation(
        "فحص العائد الإعلاني ROAS",
        {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 1.0}},
        match,
        decision={"validator": {"passed": False, "violations": [{"code": "CASH_FLOOR"}]}},
    )
    assert triage_l3["level"] == "L3"


def test_kb_flag_off_leaves_single_signal_at_l1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_synthetic_kb_doc(tmp_path, "syn_off_pb", "playbook", "فحص ROAS", "إجراء فحص ROAS.")
    monkeypatch.setenv("COD_KB_PLAYBOOKS_DIR", str(tmp_path))
    monkeypatch.setenv("COD_KB_ENABLED", "0")
    reload_index()

    state = {"summary": {"profit_week": 1000, "profit_prev": 1000, "roas": 1.0, "reject_rate": 0.1}}
    match = taxonomy.match_predefined_case("فحص ROAS", state)
    assert match["kb_hits"] == 0
    assert match["kb_kinds"] == []
    assert match["l0_eligible_kb_doc_ids"] == []
    triage = taxonomy.classify_escalation("فحص ROAS", state, match)
    assert triage["level"] == "L1"



