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

Refusal is estimated only from orders past the maximum delivery window (mature weeks in `core/estimate.py`). The post-delivery return rate \(q_i\) is estimated from mature delivered orders; returned orders are included in `delivered`, because `returned` is a subset of `delivered`. The current prior is 4% with 50 pseudo-deliveries.

Unit margin (COD):
\[
m_{i,t} = (1-r_{i,t})(1-q_i)\bigl[p_i(1-d_i)(1-\phi) - c_i\bigr] - h_i - r_{i,t} k_i
\]

## Sizes and inventory

`size_weights` represent the historical share of ordered units by size (latest 8 observed weeks), not the current inventory mix. On cold start, the builder uses a uniform prior over known inventory and core sizes. The model retains unavailable core sizes in the demand mix so a zero-stock core size is not silently removed.

Sales \(S_{ij,t} \le I_{ij,t}\). Core-size stockouts apply penalty \(\rho^{\text{size}}\) on effective demand in the simulator.

Inventory roll-forward includes refused units returning after \(L_r\) days, post-delivery returns after 14 days, and weekly replenishment to opening stock.

## MILP

- Solver: HiGHS (`highspy`), maximizing sum of V_p,d(z_p) minus total spend, with z_p = sum_g M_gp x_g.
- V = sellable orders (size level) times margin, including refusal and returns.
- Constraints: budget sum, pins, max change, min/max ad-set budget, cash floor, one discount level per product.
- Each curve is piecewise linear with SOS2 adjacency enforced by binaries.

## MPC

Rolling horizon \(H=4\) weeks: solve MILP on copied state, apply first week only (`core/mpc.py`).

## Estimation

Bayesian PyMC when available; otherwise scipy MAP + category priors on \(a,\varepsilon\).