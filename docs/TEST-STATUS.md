# Test Status

_Run by the test-and-integration worker — 2026-12-25 (local run, Windows, `.venv`)._

## Summary

| Suite | Result |
| --- | --- |
| Full suite (`pytest tests -m "not postgres"`, e2e excluded) | **109 passed, 1 deselected (postgres), 0 failed** in ~2m35s |

- Targeted re-run after fixes: `tests/backend`, `tests/redteam`, `tests/unit/test_agents*.py` → **86 passed, 1 skipped**.
- Postgres-marked tests deselected (`-m "not postgres"`); no e2e directory present.
- Baseline run before fixes was already fully green (108 passed, 1 deselected).

## Fixes made

1. **`backend/app/core/integrations.py` — `guard_check` contract mismatch (security-relevant).**
   Real `agents.guard.check()` returns `{"safe", "score", "reasons"}`, but the API route
   `backend/app/api/routes/stores.py` (`POST /{store_id}/messages`) consumes
   `guard.get("allowed", True)` / `guard.get("reason_ar")`. With the real module loaded,
   `allowed` was always missing → the injection guard **never blocked** any client message.
   Fix: `integrations.guard_check` now adapts the real result to the API contract
   (`allowed = safe`, plus a translated `reason_ar`), keeping the original `safe/score/reasons`
   keys. Verified end-to-end: injections blocked, benign messages pass. No guard pattern,
   threshold, or validator logic was changed.

## Verified integration contracts (integrations.py ↔ real modules)

- `core.engine.plan_week(state, constraints, engine)` ✔
- `sim.demo_store(seed=42, weeks=12)` ✔
- `agents.ask_team(question, state, mode, tenant_id)` ✔
- `agents.translate_constraints(message, state)` ✔
- `agents.guard.check(text)` — adapted (see fix above)
- `privacy.scrub_record(record)` / `privacy.scrub_text(text)` ✔

## Remaining failures / notes

- None failing. Two environment notes:
  - `g++` unavailable on this machine → pytensor/pymc falls back to non-compiled mode;
    first-run import + core tests are slow (~2–4 min for the suite). Harmless.
  - `pytest-asyncio` deprecation warning about `asyncio_default_fixture_loop_scope` (cosmetic).
