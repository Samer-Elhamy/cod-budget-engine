# Core + Gateway boundary repair

## Fixed in this change

- The Core refuses to issue a full weekly allocation when available cash after
  the configured Cash Floor cannot fund the requested weekly budget.
- The validator independently checks weekly-budget feasibility and actual spend
  against cash remaining after the Cash Floor.
- MILP no longer substitutes an unvalidated equal split when the solver returns
  no solution, and post-solve proportional renormalization no longer changes
  allocations after hard bounds were applied.
- Agent context receives a Core plan only when its validator result is explicitly
  `passed: true`. Rejected allocation values are not passed into LLM context.
- Gateway real/fake mode selection is explicit. Real mode requires a provider
  key or an explicitly selected Ollama model.
- A request tenant can be derived from state when no tenant_id is supplied.
  That tenant scope is applied to cache and replay identifiers.
- Provider-reported LiteLLM cost is preferred when available; otherwise the
  existing price table remains an estimate. Local pseudo-embeddings and local
  compression are recorded as zero external spend.
- Per-tenant ledger filenames include a hash suffix to avoid collisions caused
  by filename sanitization.

## Intentionally unchanged pending owner review

- The MILP mathematical objective and sign convention. These need an analytical
  fixture proving which allocation has the higher expected profit.
- Simulator stockout, demand, refusal, shipment, and return accounting.
- D0 KPI-signal labels versus simulator root-cause labels. Evaluation should use
  an explicit mapping and no-cause negative controls.

## Validation

Regression tests cover the modified boundaries. Full tests and GitHub Actions
must pass before merging. The mathematical objective and simulator accounting
remain separate owner-review tasks.
