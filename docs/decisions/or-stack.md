# Decision: OR stack

- **MILP solver:** HiGHS via `highspy` (open source, fast for weekly sizes).
- **Estimation:** PyMC 6 when install succeeds; **fallback** scipy L-BFGS-B MAP for CI and minimal history.
- **MPC:** 4-week horizon, first-week apply (receding horizon).
- **Validator:** Hard constraints only; Arabic `message_ar`; blocks invalid plans before console approval.
- **Reasons:** Template `reason_ar` from `core/reasons.py` — no LLM numerics.