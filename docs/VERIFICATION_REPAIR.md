# Verification Repair — Core, Simulation, Isolation and Gateway

This document records the implementation changes made to address the verification findings. It describes the current code path and the assumptions that still need external validation.

## Core optimization

- HiGHS now optimizes product contribution through a concave piecewise-linear model. Ad-set budget variables are explicitly linked to product spend using the attribution matrix.
- Product contribution curves use ordered spend segments with non-increasing marginal contribution. The solver therefore fills earlier, higher-value segments before later segments.
- Product discounts remain discrete. The optimizer selects among the configured discount levels in a bounded outer loop and then rebuilds the spend model.
- The reported weekly profit is expected contribution after COD fees, unit cost, shipping, refusal handling, expected post-delivery returns, and ad spend.
- Cash collected is settlement inflow, not profit. The estimate uses the model assumption of a three-day courier settlement lag and uniform daily orders, so four-sevenths of accepted COD proceeds are assumed to settle during the week.
- The optimizer fails closed when the requested weekly budget cannot fit the available cash after the cash floor, or when pinned/budget-change constraints are infeasible.

The piecewise-linear curve is an approximation, not a proof of a global optimum for the original non-linear business model. Marginal slopes are constrained to be non-increasing to keep the LP stable. Inventory is currently capped by total on-hand units; size-level substitution and stockout effects remain an approximation in the planning model.

## Estimation and ROAS

- Product history rows already contain attributed spend. The estimator no longer applies the attribution share a second time.
- History orders are counted in units, not item rows.
- Only delivered revenue contributes to history revenue. Refused orders do not inflate ROAS. Return refunds are stored separately in `returned_revenue`, so a refund larger than current-week sales cannot create an invalid negative `revenue` field. Baseline ROAS uses `revenue - returned_revenue`.
- Return-rate estimation uses mature history with a 14-day observation window and a weak Beta prior centered at four percent. The simulator attributes delayed return events back to the original order cohort, and recent cohorts are excluded while their return outcomes are still immature.

Unknown shipment statuses are not silently treated as delivered. The ingestion pipeline must normalize provider-specific statuses for revenue to be recognized.

## Simulation accounting

- Weekly demand is converted to a daily demand component once. Daily conversion signals remain daily values.
- Inventory availability is applied at the size-allocation step only. The simulator does not also shrink demand for the same stockout, avoiding double-penalizing one missing size.
- Shipping cost is charged per fulfilled order attempt, refusal cost is charged only for refused orders, and refusal probability is not multiplied into realized delivered counts a second time.
- Refused inventory returns to the same product and size.
- Post-delivery returns reverse the settled COD receipt and the original contribution, restore inventory to the original product/size, and record refund value separately from gross revenue when the return matures.
- Operating cash is reduced by ad spend, outbound shipping, and refusal handling as those outflows occur.

## PostgreSQL tenant isolation

Migration 006_store_membership_scoped_rls changes row policies from tenant-wide visibility to store-membership visibility. A user with access to one store in a tenant must not automatically read another store belonging to the same tenant. The PostgreSQL integration test now checks same-tenant cross-store reads and writes, cross-tenant writes, append-only audit records, and transaction-local context reset.

The CI database role remains a non-superuser with NOBYPASSRLS. The migration still needs to be applied and verified in the target hosted database before production approval.

## LLM Gateway

- Exact cache keys preserve prompt case and include tenant, model, temperature, and response-format identity.
- Replay identities include tenant and temperature. Legacy default-tenant fixtures remain readable without creating a cross-tenant fallback.
- LLM calls made by diagnosis, constraint translation, and creative generation now carry the store tenant through to the Gateway.
- A store request with kind=creative now calls the creative path rather than the diagnosis path.
- Per-run halting budgets are keyed by run_id. All sequential agent steps in one team run share the same run ID, so one tenant's usage cannot consume another run's per-run cap.
- The tenant cumulative cap remains process-local; it is a safety guard, not a durable billing ledger.

## Privacy

- PII scrubbing now recursively processes arrays and nested objects.
- Production requires an explicit PII_SALT of at least 32 characters. The development fallback is not accepted in production.
- The .env.example documents the production variable.

## Verification

The changes add regression coverage for:
- Profit hand-calculation and analytic-vs-finite-difference marginal profit.
- Allocation direction, pinning, cash feasibility, and discount constraints.
- Return-rate maturity and double attribution.
- Daily/weekly simulation units, inventory restoration, and delivered/returned history.
- Same-tenant cross-store RLS and connection transaction-context cleanup.
- Gateway tenant propagation, exact-key case preservation, temperature-aware replay, legacy fixture compatibility, and per-run halting.
- Nested PII scrubbing and required production salt.

External LLM provider calls, live connector credentials, hosted PostgreSQL rollout, production deployment, and production traffic are not verified by repository CI alone.
