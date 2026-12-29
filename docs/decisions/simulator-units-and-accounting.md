# Simulator units and accounting

This decision defines the time units and accounting shared by `sim/` and `core/`.

## Units

The model time step `t` is one week. `sim/config.py`, `core/estimate.py`, `core/milp.py` and `core/reference.py` all use weekly values.

| Parameter | Unit |
| --- | --- |
| `x` | EGP per week |
| `a`, `b` | orders per week |
| `kappa` | EGP of weekly adstock |
| `lam` | fraction of adstock carried to the next week |
| `kappa_r` | EGP per week |

The simulator computes adstock, expected demand and the refusal rate once per week. It then draws daily demand with mean `D_week / 7`. That is the only conversion from weekly to daily. The first simulated week starts from steady-state adstock `x / (1 - lam)`.

The saturating curve is the only source of demand. Impressions and clicks are reporting metrics. For compatibility with existing cause files, `ctr_mult` and `cvr_mult` scale `a`.

## Accounting

- `orders = delivered + refused`. Demand lost to stockouts is reported separately as `unfilled_demand`.
- Refusal rate is `refused / orders`.
- `returned` is the subset of `delivered` sent back after delivery. A return reverses revenue and product cost in the week of the order. Outbound shipping is still paid.
- `revenue` is the discounted price of kept orders. ROAS is `revenue / spend`.
- Profit is `kept * (p_eff * (1 - phi) - c) - orders * h - refused * k - spend`. In expectation this equals the plan's margin `m` times shipped orders.
- Cash is opening cash plus settled COD collections, minus ad spend, shipping, refusal costs and replenishment purchases. Opening inventory is treated as already paid, so product cost leaves cash when stock is replenished.
- `cash_collected` in simulator KPIs remains gross settled collections. `cash_out`, `net_cash_flow` and `cash_balance` are also reported.

## Inventory and calibration

- Each size is replenished to its opening level at the start of every week, counting units in transit. Set `replenish_inventory=False` to disable this.
- The no-cause control runs at about 190 orders per week, ROAS near 3.4 and refusal near 20% at 18,000 EGP per week.
- `courier_delay_refusal` adds 0.25 to refusal so that it is detectable above D0's fixed 0.35 threshold.
- `size_stockout_pressure` removes the core sizes of `p1` while active.
- `price_change` also moves demand through the price elasticity.
- `tracking_break` lowers attribution coverage only for snapshots of its active weeks.

## Planner

`core/milp.py` uses a piecewise-linear approximation of weekly contribution and minimizes spend minus contribution. The previous objective had the opposite sign. Discounts are chosen by expected contribution.

## Evaluation inputs

`build_case_snapshot()` adds `summary.profit_week`, `summary.profit_prev` and `summary.cash_collected`. The last one carries the closing cash balance, because D0 reads a negative value there as cash pressure. The planner wrapper removes `summary` before calling `core`.

D0 itself is unchanged. It flags any decrease in weekly profit, so roughly half of the control runs raise `profit_drop`. A materiality threshold, a baseline-relative refusal rule and a minimum sample size are candidates for the next D0 review.
