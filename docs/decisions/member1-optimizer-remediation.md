# Member 1: optimizer remediation

## Fixed
- Planner was a pure LP (no integer variables). Now a MILP with SOS2 segment binaries and binary discount choice.
- Mixed ad sets: curves are built per product on `z_p = sum_g M_gp x_g`, not per ad set with other spend frozen. Rows summing over 100% are refused.
- Discount, spend, refusal and stock are in one objective. `discount_options` is now enforced.
- Size-level stock and core-size stockouts. The old code deleted inventory rows when the solve failed.
- `min/max_budget_per_adset` were ignored. Rounding could break the max-change limit (7 of 320 simulated weeks).
- Solver states: optimal, feasible, infeasible, failed. A refusal cannot be overridden by the validator.
- Estimation: no fallback to immature history, unresolved weeks are not 0% refusal, returns are modelled.
- PyMC crashed on 1-CPU machines and silently fell back to MAP; it now samples with `cores=1`.

## Assumptions to review (with Member 2)
- Core-size demand cannot be substituted; other sizes can.
- Core stockout penalty 0.35, copied from `SimConfig`.
- Return-rate prior 0.04 with weight 50 deliveries; last 2 weeks excluded.

## Results (seeds 42-81, 8 weeks, statistics unchanged)
| | before | after |
|---|---|---|
| Mean profit A / A2 | 15822 / 16629 | 15822 / 16629 |
| Mean profit MILP | 18664 | 18035 |
| H1 (B > A) | supported, p=0.011 | supported, p=0.020 |
| H2 (B > A2) | not supported, p=0.061 | not supported, p=0.111 |
| H3 | supported | supported |
| Invalid MILP weeks | 7/320 | 0/320 |

- New minus old MILP profit: -629 EGP, 95% CI [-2111, 823].
- With base true parameters: -282 EGP, 95% CI [-1359, 780] (injected causes are not in those parameters).
- No planning state had a zero core size, so the stockout rule did not drive the difference.

## Still open
- MPC returns the single-week MILP decision: there is no real lookahead.
- `eps` has no likelihood term, so discounts rest on the prior.
- Aggregate mode (coverage < 70%) only sets a flag.
- Cash floor covers ad spend only, not shipping, refusal costs or restock.
- Rotation is applied after optimization and changes attribution in the simulator.
- H3 code tests non-inferiority on the point estimate, not the p-value. H4 is not a factorial run.
- A/A2 get no history for mixed ad set g5 (simulator row assignment).
- Posterior uncertainty is not used; exposing it needs a contract change (Member 4).
