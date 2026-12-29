# Mathematical model (OR slice)

Reference: `docs/PLAN.md` section 3. Numbers in production always come from code; this doc mirrors implementation in `sim/` and `core/`.

## Attribution

- Decision variable \(x_g\): weekly spend on ad set \(g\).
- Product spend: \(\tilde{x}_i = \sum_g M_{ig} x_g\) with matrix \(M\) from Purchase events.
- If attribution coverage \(< 0.70\), planner sets `fallback.aggregate_mode` and uses account-level aggregation.

Learning cap: \(G_{\max} = \lfloor B / x_{\text{learn}}\rfloor\), \(x_{\text{learn}} \approx 50 \cdot \text{CPA}\).

## Demand and adstock

The time step \(t\) is one week. See `docs/decisions/simulator-units-and-accounting.md` for units, calibration and accounting.

\[
A_{i,t} = \tilde{x}_{i,t} + \lambda_i A_{i,t-1}
\]
\[
D_i = \bigl(b_i + a_i(1 - e^{-A_i/\kappa_i})\bigr)\, g(d_i)
\]

Discounts \(d \in \{0,0.1,0.2,0.3\}\), elasticity:
\[
g(d) = \min\left((1-d)^{-\varepsilon_i}, g_{\max}\right)
\]

## Refusal and margin

\[
r_{i,t} = r_i^0 + \rho_i\left(1 - e^{-\tilde{x}_{i,t}/\kappa_i^r}\right)
\]

Refusal is estimated only from orders past the maximum delivery window (mature weeks in `core/estimate.py`).

Unit margin (COD):
\[
m_{i,t} = (1-r_{i,t})\bigl[p_i(1-d_i)(1-\phi) - c_i\bigr] - h_i - r_{i,t} k_i
\]

## Sizes and inventory

Sales \(S_{ij,t} \le I_{ij,t}\). Core-size stockouts apply penalty \(\rho^{\text{size}}\) on effective demand in the simulator.

Inventory roll-forward includes refused units returning after \(L_r\) days, post-delivery returns after 14 days, and weekly replenishment to opening stock.

## MILP

- Solver: HiGHS (`highspy`) maximizing approximate weekly profit.
- Constraints: budget sum, \(\pm\)20–30% change vs last week, cash floor, inventory caps, one discount level per product.
- Piecewise-linear segments approximate \(1 - e^{-x/\kappa}\).

## MPC

Rolling horizon \(H=4\) weeks: solve MILP on copied state, apply first week only (`core/mpc.py`).

## Estimation

Bayesian PyMC when available; otherwise scipy MAP + category priors on \(a,\varepsilon\).