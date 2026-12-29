# Sealed Evaluation Protocol (Diagnosis — Family 2)

> **Status: DRAFT — Pending Supervisor Approval (مسودة — تنتظر موافقة المشرف)**  
> **Date:** 2026-12-29  
> **References:** `docs/decisions/0000-pre-start-decisions.md` (Decision 3), `experiments/preregistration.md` (Family 2), `sim/CAUSES_SEALED_README.md`, `agents/prompts/FROZEN.lock`, `contracts/causes.schema.json`, `contracts/diagnosis.schema.json`  
> **Sealed set status:** NOT created, NOT accessed, NOT opened.

This document defines the governance, hard pre-unseal gates, single-shot evaluation procedure, metrics, and post-unseal rules for evaluating the diagnosis agent pipeline on **sealed root causes** (`sim/causes_sealed.json`). Nothing in this protocol takes effect until approved and signed by the supervisor below.

---

## 1. Isolation & Access Control

1. **Independent authorship (Decision 0000 #3):** The real `sim/causes_sealed.json` file must be authored exclusively by the supervisor or an independent reviewer outside the agent engineering path.
2. **Strict non-access before freeze:** Neither agent developers nor AI coding agents may create, open, inspect, copy, summarize, or tune against `sim/causes_sealed.json` before all hard gates in Section 2 are signed off.
3. **Repository hygiene:** `sim/causes_sealed.json` remains in `.gitignore` and must never be committed to the public repository, PR diffs, test fixtures, or logs.
4. **Separation from known causes:** Development, debugging, prompt design, and dry-run evaluation use `sim/causes_known.json` only. Results on known causes and sealed causes are always reported in separate tables and never pooled.
5. **No KB leakage:** Any domain playbooks added to `kb/playbooks/` must come from approved, independently authored COD references and must not derive from or mirror `sim/causes_sealed.json`.

---

## 2. Pre-Unseal Checklist (Hard Gates)

All gates below must be verified and checked off **before** `sim/causes_sealed.json` is unsealed:

- [ ] **Decision sign-off:** Supervisor signs `docs/decisions/0000-pre-start-decisions.md` (including Decision 2 on test families and Decision 3 on sealed-cause authorship) and approves this protocol.
- [ ] **Simulator integrity:** Open simulator defects affecting causal signals (e.g., `sim/causes.py` handling of `ctr_mult` / `cvr_mult` and `sim/engine.py` accounting) are fixed and verified by the OR/Simulator owner, or formally recorded as known limitations prior to unsealing.
- [ ] **Known-cause baseline complete:** Reproducible evaluation on `sim/causes_known.json` is completed, reviewed, and archived with versioned config and costs.
- [ ] **Prompt freeze verified:** All 6 prompt files listed in `agents/prompts/FROZEN.lock` are finalized; `verify_frozen()` and `tests/unit/test_prompt_freeze.py` pass across platforms with zero drift.
- [ ] **Code & taxonomy lock:** Diagnosis taxonomy, D0 rules, guard logic, `number_guard`, and escalation thresholds are frozen at a tagged commit SHA before unsealing.
- [ ] **Harness & budget locked:** Exact evaluation command, model IDs (including cascade order), Gateway flags (cache/VOI/compression/ledger/replay), token/USD budget cap, and CRN seed list are recorded in writing.
- [ ] **Zero-contamination attestation:** Agent lead confirms in writing that no member of the agent path viewed `sim/causes_sealed.json` parameters prior to the run.

---

## 3. Single-Shot Blind Evaluation Procedure

1. **Pre-run verification:** Record the Git commit SHA, Python environment, Gateway configuration, and SHA-256 hashes from `agents/prompts/FROZEN.lock`. Abort immediately if `verify_frozen()` reports any drift.
2. **Evaluation arms (Family 2):**
   - `d0`: deterministic rule-based baseline (0 tokens, `$0.00` cost).
   - `s`: multi-agent diagnostic team without critic.
   - `s_plus`: full multi-agent diagnostic team with critic.
   - Optional pre-specified ablation: KB disabled vs. KB enabled (`COD_KB_ENABLED=0|1`) only if approved playbooks exist prior to freeze.
3. **Common Random Numbers (CRN):** Use a fixed, pre-registered seed list (aligned with `experiments/preregistration.md`) across all arms and all sealed scenarios plus a no-cause control scenario.
4. **Reproducibility & audit trail:** Run with Gateway record/replay enabled so every LLM call records a `replay_id`, model name, input/output/cached tokens, latency, and provider-reported/estimated USD cost (kept strictly separate from mock runs).
5. **Single-shot rule:** No prompt edits, threshold tuning, cause-ID remapping, or retries aimed at improving scores are permitted after inspecting sealed outputs. Technical infrastructure crashes (e.g., transient API timeout) may be resumed from the ledger without modifying code or prompts, and must be logged in Section 5.
6. **Post-run verification:** Re-run `verify_frozen()` after evaluation completes and confirm hashes match the pre-run snapshot exactly.
7. **Output handling:** Save aggregate metrics and anonymized trace summaries without printing raw `sim_params` from `sim/causes_sealed.json` into public reports.

---

## 4. Metrics & Statistical Analysis

All metrics follow exact matching against the pre-registered schema (`contracts/causes.schema.json` / `contracts/diagnosis.schema.json`). No post-hoc proxy mapping is permitted as a primary endpoint.

### Primary Endpoints (Confirmatory — Family 2)
- `hit_at_1`: fraction of non-control scenarios whose top-ranked cause ID matches the true sealed cause ID.
- `hit_at_3`: fraction of non-control scenarios where the true sealed cause ID appears in the top 3.
- `mrr`: mean reciprocal rank of the true sealed cause ID.
- `precision`, `recall`, `f1`: macro-averaged across scenarios/causes using exact IDs.

### Secondary & Safety Endpoints
- `control_false_positive_rate`: fraction of no-cause control runs predicting a non-`unknown` root cause.
- `number_guard_flag_rate`: fraction of responses containing ungrounded numeric claims.
- `guard_block_rate` / `critic_rejection_rate`: safety interception rates across runs.
- `tokens_in`, `tokens_out`, `tokens_cached`, `real_cost_usd`, and wall-clock latency per query (separating cold vs. warm cache where measured).
- Breakdown by cause family (e.g., `creative`, `logistics`, `market`, `inventory`, `measurement`, `pricing`), if metadata is disclosed post-run.

### Statistical Procedure
- Compute paired per-seed differences between arms (`s` vs `d0`, `s_plus` vs `d0`, `s_plus` vs `s`).
- Report percentile bootstrap 95% confidence intervals alongside point estimates.
- Apply the pre-registered multiplicity control for Family 2 aligned with `experiments/preregistration.md` (exact α allocation and graphical ordering to be finalized by the supervisor before unsealing).
- Negative, null, and inconclusive results must be reported verbatim.

---

## 5. Post-Unseal Governance & Deviations Log

- Once `sim/causes_sealed.json` outputs are inspected, that sealed set is **spent** for confirmatory claims.
- Any subsequent code, prompt, taxonomy, or threshold change evaluated on the same set must be explicitly labeled **exploratory / post-hoc**.
- A new confirmatory claim requires a brand-new sealed set authored independently by the supervisor and a new freeze tag.

### Deviations Log (empty — pending run)

| Date | Phase | Deviation / Event | Impact | Approved By |
|---|---|---|---|---|
| — | — | None yet (evaluation not run) | — | — |

---

## 6. Pending Supervisor Approval

| Role | Name | Decision | Signature | Date |
|---|---|---|---|---|
| Supervisor | __________ | Pending | __________ | ____ |
| Agent Lead | __________ | Pending | __________ | ____ |
| OR / Simulator Lead | __________ | Pending | __________ | ____ |

> **Open items requiring supervisor confirmation before approval:**
> 1. Exact seed count and α-allocation within Family 2 (`s` vs `d0`, `s_plus` vs `d0`, `s_plus` vs `s`).
> 2. Target real-LLM model IDs, cascade model, and hard USD budget cap for the sealed run.
> 3. Whether `COD_KB_ENABLED=1` is part of the confirmatory Family 2 comparison or an exploratory ablation.
> 4. Whether `d0` calibration and `sim/causes.py` fixes are prerequisites before sealing `sim/causes_sealed.json`.
