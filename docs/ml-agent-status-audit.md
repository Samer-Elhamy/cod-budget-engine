# `ml-agent-improvements` Status Audit

Date: 2026-12-29  
Branch: `ml-agent-improvements` (HEAD `016cef8c56af9028affe073b98d81552495b8b28`)  
Mode: Inspection-only audit (no source fixes, commits, pushes, merges, or resets performed).

> **Working tree note:** `git status --short` showed `M sim/seed_demo.json` and 17 untracked VCR JSON files under `tests/fixtures/vcr/` (side effects from running existing pytest/simulator code without `GATEWAY_ENABLE_REPLAY=0`). None were reverted or deleted.

> **Branch drift finding:** Merge commit `016cef8` pulled `origin/main` at `103578a`, but **`origin/main` has since advanced to `41f5edf`** with two merged PRs that touch Member 2 files:
> - `ab8849e` (*Fix Core cash safety and LLM Gateway boundaries (#5)*) — modifies `agents/team.py` (adds `plan_week_blocked` so rejected Core allocations never enter LLM context).
> - `41f5edf` (*Merge Member 4 backend hardening*, commits `c924d14`, `1eac229`, `85a2833`) — modifies `agents/__init__.py` (adds `tenant_id` to `translate_constraints` and `creative`, adds `"blocked": False`) and **already fixes the backend `allowed`/`safe` bug** in `origin/main:backend/app/api/routes/stores.py`.

---

## A. Complete Task Checklist Grouped by Responsibility

Sources: `docs/PLAN.md`, `docs/REMAINING.md`, `docs/REPAIR_REVIEW.md`, `docs/risk-register.md`, `docs/decisions/0000-pre-start-decisions.md`.

Your branch (`ml-agent-improvements`) owns **Member 2: Agents & Diagnosis** (`agents/`, `tests/redteam/`, plus the KB code added in `kb/`).

### 1. My Individual Responsibilities (Member 2 — Agents & Diagnosis)

| Task | Status |
|---|---|
| Number Guard (strict grounding, sign/loss, Arabic/EN, structured audit) | **COMPLETED and verified** |
| Prompt-injection hardening in `agents/` (`guard.py`, `team.py` critic fail-closed, redteam suite) | **COMPLETED and verified** |
| Prompt freeze (`FROZEN.lock` + cross-platform line-ending normalization) | **COMPLETED and verified** |
| Mock diagnosis evaluation harness (`agents/eval_diagnosis.py`, history-derived `metrics_summary`) | **COMPLETED and verified** |
| Local KB retrieval engine (`kb/` + opt-in diagnostician integration, ground-truth isolated) | **IMPLEMENTED but not fully verified** (engine verified; `kb/playbooks/` empty, so no end-to-end populated-KB run) |
| Sync `ml-agent-improvements` with latest `origin/main` (`41f5edf`) & resolve `agents/__init__.py` / `agents/team.py` overlap | **NOT STARTED** |
| D0 accuracy & taxonomy mismatch (symptom labels vs root-cause IDs; `low_roas < 1.2` gives 100% false positive on baseline) | **NOT STARTED** (blocked on domain/owner calibration decision) |
| Real-LLM diagnosis evaluation on known causes (non-mock provider, real tokens/cost) | **NOT STARTED** |
| Real-LLM / blind diagnosis evaluation on sealed causes | **BLOCKED** |
| `agents/trigger.py` negative-profit drop handling (`-100 → -500` returns `False`) | **NOT STARTED** |
| Guard `tenant_id` passthrough in `translate_constraints` and `creative` | **PARTIALLY COMPLETED** (fixed on `origin/main` in `41f5edf`; not yet merged into `ml-agent-improvements`) |

### 2. Shared Team Responsibilities (Touching Member 2)

| Task | Partners | Status |
|---|---|---|
| Previous branch integration (`origin/main` `103578a` into `ml-agent-improvements`) | All | **PARTIALLY COMPLETED** (`016cef8` merged `103578a`, but stale vs `origin/main` `41f5edf`) |
| Backend `allowed`/`safe` guard mismatch (`stores.py:259`) + `/ask` pre-guard | Member 2 + Member 4 | **PARTIALLY COMPLETED** (broken on `016cef8`; **already fixed on `origin/main` `41f5edf`**) |
| Wire `d0`/`s`/`s_plus` modes into API & frontend (`ask.tsx` has no mode selector; `stores.py:284` passes `mode=None`) | Member 2 + Member 4 + Member 5 | **PARTIALLY COMPLETED** |
| Domain playbooks in `kb/playbooks/` (authored, licensed, non-simulator) | Member 2 + Member 7 | **NOT STARTED** (`kb/playbooks/` is empty) |
| Reject Core `plan_week` allocations with `validator.passed != True` from LLM context | Member 1 + Member 2 | **PARTIALLY COMPLETED** (fixed on `origin/main` in `ab8849e`; not yet on `ml-agent-improvements`) |
| Re-freeze prompts after any taxonomy/objective prompt edits, before opening sealed causes | Member 2 + Supervisor | **BLOCKED** (until prompt/taxonomy decisions & sealed causes are ready) |
| Simulator sealed-cause infrastructure (`sim/causes.py` `ctr_mult`/`cvr_mult` dead-code bug) & `sim/engine.py` economics | Member 1 + Member 2 | **PARTIALLY COMPLETED** (bugs confirmed; awaiting OR owner fix) |
| `or_tools.metrics_summary` handling of negative spend message & unit tests for negative profit / `baselines._roas_by_adset` | Member 1 + Member 2 | **PARTIALLY COMPLETED** |

### 3. Tasks Belonging to Other Team Members

- **Member 1 — OR Engine (`core/`, `sim/`, `experiments/`):**
  - Fix `core/milp.py` objective sign inversion (`col_cost` minimization signs with `highspy.ObjSense.kMaximize` + negated `expected.profit`) — **NOT STARTED** (explicitly left open in `docs/REPAIR_REVIEW.md` and `origin/main:docs/review/core-gateway-boundary-owner-review.md`).
  - Fix `sim/engine.py` economics (`orders_float / days_per_week`, `margin_unit * delivered` double refusal penalty, unused `eff_demand`) — **NOT STARTED**.
  - Fix `sim/causes.py:53-64` dead-code bug skipping `ctr_mult` and `cvr_mult` — **NOT STARTED**.
  - Tighten `tests/unit/core/test_core.py` validator/optimality tests — **NOT STARTED** on `016cef8` (partial cash-safety additions exist on `origin/main` `ab8849e`).
  - Re-run `experiments/run_all.py` for H1–H4 (currently negative in `experiments/results/summary.json`) — **NOT STARTED**.
- **Member 3 — Token Gateway (`gateway/`):**
  - Gateway tenant isolation, cost meter, provider-error handling (`c678f36`) — **IMPLEMENTED**, further hardened on `origin/main` (`ab8849e`), with remaining gaps (end-to-end multi-tenant `Gateway.complete()` tests, `req.model="fake/..."` bypass, `None` vs `"default"` collision).
  - Full cold/warm benchmark on realistic diagnosis workload (`gateway/bench_results.json` is still a single tiny 101-token call) — **NOT STARTED**.
- **Member 4 — Backend, Connectors & Privacy (`backend/`, `connectors/`, `privacy/`):**
  - Ingestion/planning/approvals/reporting (`f97a3e2`), Celery tests (`103578a`), backend hardening + `006_store_membership_scoped_rls.py` + `stores.py` guard fix (`41f5edf` on `origin/main`) — **IMPLEMENTED on `origin/main`**.
  - PostgreSQL RLS test execution — **BLOCKED locally** (no Postgres/Docker); configured in `.github/workflows/ci.yml`, but `tests/backend/conftest.py` forces SQLite for API tests.
  - `backend/app/tasks.py` ContextVar reset in `finally` — **NOT STARTED** (on `016cef8`).
- **Member 5 — Frontend (`frontend/`):**
  - Route rename & build fixes (`c678f36`) — **IMPLEMENTED**; Member 4 handoff for nullable sales/cash/profit fields and `products`/`google_ads` upload types — **NOT STARTED**.
  - Mode selector (`d0`/`s`/`s_plus`) on `frontend/src/routes/app/stores/$storeId/ask.tsx` — **NOT STARTED**.
- **Member 6 — Ops & E2E (`deploy/`, `.github/`, `tests/e2e/`):**
  - CI/Docker/smoke configs exist; production deployment, secrets, backups, and live Playwright smoke run — **NOT STARTED / BLOCKED** (needs production credentials, risk register G6).
- **Member 7 / Founder / Supervisor (Data, Business, Legal, Sealed Set):**
  - External dataset download & mapping (`docs/data/dataset-search.md`) — **NOT STARTED**.
  - Legal entity/MoU, lawyer review, Meta verification, 20 interviews, 2 paid 14-day pilots — **BLOCKED / External** (risk register G1–G4, G7).
  - Pre-start Decisions `0000` sign-off & supervisor-authored `sim/causes_sealed.json` — **BLOCKED / External** (risk register G5).

---

## B. Completed Tasks with Evidence

| Task | Commit(s) | Key Files | Tests & Local Results |
|---|---|---|---|
| **Number Guard** | `0153821` | `agents/number_guard.py`, `agents/roles/base.py`, `agents/__init__.py` | `tests/unit/test_number_guard.py`: **39 passed** |
| **Prompt-injection hardening (`agents/` layer)** | `0153821`, `523aaa1` | `agents/guard.py`, `agents/team.py` (fail-closed critic + output check) | `tests/redteam/test_injection.py`: **190 passed** |
| **Prompt freeze + cross-platform verification** | `c678f36` (merged in `016cef8`) | `agents/prompts/FROZEN.lock`, `agents/prompts/__init__.py`, `.gitattributes`, `.github/workflows/ci.yml` | `tests/unit/test_prompt_freeze.py`: **2 passed**; `test_prompt_freeze_when_locked` in `test_agents.py`: **PASSED** |
| **Mock diagnosis evaluation & history-derived KPIs** | `b1b6ab3`, `c678f36` | `agents/eval_diagnosis.py`, `agents/tools/or_tools.py` | `tests/unit/test_eval_diagnosis.py`: **12 passed** |
| **KB retrieval engine (code & safety controls only)** | `bf820d3` | `kb/__init__.py`, `kb/loader.py`, `kb/models.py`, `kb/search.py`, `kb/tokenize.py`, `docs/data/knowledge-base.md` | `tests/unit/kb/test_search.py`: **11 passed** *(engine only; `kb/playbooks/` is empty)* |

**Additional local test evidence:**
- Combined unit/KB/redteam/contract run (`GATEWAY_ENABLE_REPLAY=0 GATEWAY_FAKE_ONLY=1`): **293 passed, 1 failed** (the single failure was `test_replay_mode_deterministic`, expected because `GATEWAY_ENABLE_REPLAY=0` was set to prevent new VCR writes; it passed in the earlier default-env run where `tests/unit/test_gateway.py` was **11 passed in 0.04s**).
  - Exact suite counts verified via `--collect-only`: `kb` (11), `redteam` (190), `number_guard` (39), `eval_diagnosis` (12), `prompt_freeze` (2), `privacy` (5), `contracts` (2), `connectors` (2), plus `agents` (10), `trigger` (2), `core` (6), `sim` (2), `gateway` (11).
- Backend SQLite smoke: `tests/backend/test_api_smoke.py`: **3 passed in 1.03s**.
- Prior run backend tests: `test_tenant_isolation.py` (1 passed, SQLite), `test_rls_postgres.py` (**SKIPPED** — no local PostgreSQL), `test_acceptance_guards.py` (2 passed), `test_ingestion_workflow.py` (3 passed), `test_celery_tasks.py` (2 passed).

---

## C. Incomplete Tasks & Quality/Accuracy/Testing Issues

1. **D0 accuracy & taxonomy mismatch — CONFIRMED FAILING:**
   - Live run of `eval_diagnosis.run_mock_evaluation(seeds=[42,43,44], modes=["d0"])`:
     - `strict_exact_id`: `hit_at_1=0.0`, `hit_at_3=0.0`, `precision=0.0`, `recall=0.0`, `f1=0.0`, `mrr=0.0`.
     - `documented_proxy_map`: all **`0.0`**.
     - `control_false_positive_rate`: **`1.0`** (100% false positives on no-cause control).
   - Root cause in `agents/d0.py`: emits metric symptoms (`reject_rate_up`, `profit_drop`, `low_roas`, `cash_pressure`, `unknown`) rather than simulator root-cause IDs; `_rule_spend` fires at `roas < 1.2` while baseline `demo_store` ROAS is `~0.26–0.60`; history-derived `profit_week`/`profit_prev`/`cash_collected` are `None` so `_rule_profit_drop` and `_rule_cash` never fire on `history`-only snapshots.
2. **Backend `allowed`/`safe` guard mismatch — STILL BROKEN on `ml-agent-improvements`:**
   - `backend/app/api/routes/stores.py:259` checks `if not guard.get("allowed", True):`, while `agents/guard.py:230` returns `{"safe": ..., "score": ..., "reasons": ...}` (no `"allowed"` or `"reason_ar"`). Fails **open** on `/messages`.
   - `/ask` (lines 277–288) does not run `guard_check` or `scrub_text` before calling `ask_team` (though `ask_team` checks internally).
   - **Already fixed on `origin/main` (`41f5edf`)** at lines 376 and 431. Merging latest `origin/main` resolves this cleanly.
3. **Branch integration stale (`016cef8` vs `origin/main` `41f5edf`):**
   - `ml-agent-improvements` is missing PR #5 (`ab8849e`) and Member 4's hardening (`41f5edf`), which overlap in `agents/__init__.py` and `agents/team.py`.
   - Notably, Member 4's diff to `agents/__init__.py` drops `guard.wrap_untrusted(...)` and `number_guard.audit_structured(...)` if naively overwritten — **manual conflict care required** when integrating.
4. **Domain playbooks (`kb/playbooks/`) — EMPTY:**
   - `kb/playbooks/` contains 0 files. KB integration is verified with synthetic temp playbooks only; real COD retrieval behavior is untested.
5. **Real-LLM Agent Evaluation — NOT STARTED:**
   - `agents/eval_diagnosis.py` only implements `run_mock_evaluation` (`fake/text-gen`). No real-provider evaluation script, run report, real token count, or real cost measurement exists (`real_tokens=None`, `real_cost_usd=None`).
6. **Simulator `ctr_mult` / `cvr_mult` dead-code bug:**
   - In `sim/causes.py:53-64`, `if key.endswith("_mult"): ... continue` unconditionally skips `ctr_mult` and `cvr_mult`, making lines 61–62 unreachable. Any sealed/known cause using `ctr_mult` or `cvr_mult` silently has no effect.
7. **Other verified quality/test gaps:**
   - `agents/trigger.py:12`: `if float(pp) > 0` ignores worsening negative profit (`-100 → -500` returns `False`).
   - `frontend/src/routes/app/stores/$storeId/ask.tsx`: no `d0`/`s`/`s_plus` selector; `backend/app/api/routes/stores.py:284` passes `mode=None`.
   - `agents/tools/or_tools.py:103-104`: negative spend returns `roas=None` with `"missing or zero"` wording; no unit tests for negative profit in `metrics_summary` or negative spend.
   - `core/milp.py` objective sign inversion & `sim/engine.py` accounting bugs remain open (Member 1 ownership).
   - `tests/backend/test_rls_postgres.py` has not been executed locally (no Postgres/Docker).

---

## D. Blocked Tasks & Dependencies

| Blocked Task | Blocked By |
|---|---|
| **Real-LLM evaluation on sealed causes** | (1) Supervisor authoring `sim/causes_sealed.json` (file does not exist; Risk Register G5 & Decision 0000 #3), (2) finalized/calibrated D0 & prompt set re-frozen *before* opening sealed set, (3) real LLM API keys + real-provider runner in `eval_diagnosis.py`, (4) fixing `sim/causes.py` `ctr_mult`/`cvr_mult` & `sim/engine.py` economics so simulated signals are valid. |
| **Populated-KB evaluation (`COD_KB_ENABLED=1`)** | Approved, separately authored, licensed COD playbooks added to `kb/playbooks/` (Member 2 + Member 7). |
| **D0 threshold/taxonomy fix** | Owner/team agreement on symptom-vs-root-cause taxonomy and expected healthy ROAS range (after `sim/engine.py` economics are fixed). |
| **Re-freezing prompts** | Any changes made to `agents/prompts/*.txt` for taxonomy/objective alignment; must lock *before* sealed evaluation. |
| **Local PostgreSQL RLS verification** | Installing PostgreSQL or Docker locally (or obtaining CI run logs). |
| **Production deployment / live E2E / pilots / legal** | External credentials (G6), legal entity & lawyer review (G1, G7), Meta verification (G2), 20 interviews (G3), 2 pilots (G4), and fixing Core MILP beating A/A2. |

---

## E. Recommended Execution Order

1. **Sync `ml-agent-improvements` with `origin/main` (`41f5edf`) first** (preserving both your `number_guard` + `guard.wrap_untrusted` changes AND Member 4's `tenant_id` / `blocked` / `stores.py` `allowed`/`safe` fixes AND PR #5's `plan_week_blocked` in `agents/team.py`).
2. **Coordinate with Member 1** to fix `sim/causes.py` (`ctr_mult`/`cvr_mult`), `sim/engine.py` accounting, and `core/milp.py` objective sign before calibrating D0 thresholds or running real evaluations.
3. **Clean up minor Agent/Tool gaps** (`agents/trigger.py` negative-profit drop, `or_tools.py` negative-spend reason + tests for negative profit/spend, and align `d0`/`s`/`s_plus` API/UI mode handoff with Members 4 & 5).
4. **Add approved domain playbooks** to `kb/playbooks/` (if KB is included in the real-LLM benchmark) and test retrieval end-to-end with `COD_KB_ENABLED=1`.
5. **Resolve D0 taxonomy & threshold calibration** with agreed cause↔symptom mapping and scenario fixtures (validating `control_false_positive_rate` drops from `1.0`).
6. **Build & run real-LLM evaluation on known causes** (`sim/causes_known.json` only) with real tokens/cost logging, comparing D0 vs S vs S+ (and KB on/off if playbooks are ready).
7. **Re-freeze `agents/prompts/FROZEN.lock`** (if any prompt changed) and verify cross-platform hash test passes.
8. **Only after freeze:** receive supervisor-authored `sim/causes_sealed.json` and run the blind sealed evaluation separately.

---

## F. Must-Complete Tasks Before Safely Merging `ml-agent-improvements`

1. **Resolve working-tree artifacts** (decide whether to discard/ignore the modified `sim/seed_demo.json` and 17 untracked VCR files under `tests/fixtures/vcr/`).
2. **Merge latest `origin/main` (`41f5edf`) into `ml-agent-improvements`** while preserving:
   - Your `number_guard`, `guard.wrap_untrusted`, KB integration, and fail-closed critic logic.
   - `origin/main`'s `stores.py` `allowed`/`safe` fix (verify `/messages` fails closed on injection with an explicit backend test).
   - `origin/main`'s `tenant_id` passthrough in `translate_constraints`/`creative` and `plan_week_blocked` guard in `agents/team.py`.
3. **Re-run the full relevant suite cleanly** after integrating `origin/main` (`tests/unit/test_number_guard.py`, `tests/redteam/test_injection.py`, `tests/unit/kb/`, `tests/unit/test_eval_diagnosis.py`, `tests/unit/test_prompt_freeze.py`, `tests/unit/test_agents.py`, `tests/unit/test_gateway.py`, and backend tests).
4. **Document scope honestly in PR description:** Explicitly keep unstarted/blocked items (D0 calibration, `kb/playbooks/` content, real-LLM evaluation, sealed causes, `core/milp.py`, `sim/causes.py`) flagged as open follow-ups rather than claiming they are complete.
5. **Confirm CI passes on GitHub** (especially PostgreSQL RLS + `prompt-freeze-cross-platform` matrix + frontend build/typecheck).
