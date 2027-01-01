# Preregistration — H1–H4

**Margin of non-inferiority (H3):** M = 0.05 on 8-week mean profit-after-refusal-and-shipping (EGP, normalized per seed).

**Primary simulation:** Egyptian COD apparel store (`sim.demo_store`), 8 evaluation weeks, policies compared under common random numbers (CRN).

## Hypotheses

| ID | Hypothesis |
|----|------------|
| **H1** | Engine B (MILP+MPC) achieves higher mean 8-week profit than baseline **A** (equal / keep-last-week). |
| **H2** | Engine B achieves higher mean 8-week profit than baseline **A2** (media-buyer rules). |
| **H3** | B is **non-inferior** to A and A2 with margin M=0.05 **and** superior on at least one baseline (Bretz graphical procedure, family 1). |
| **H4** | Factorial: engine × estimator × attribution mode affects profit and cash risk (secondary endpoints). |

## Test families (multiplicity)

1. **Family 1 (profit):** pairwise B vs A, B vs A2 — Bretz graphical gate at α=0.05.
2. **Family 2 (diagnosis):** accuracy on **sealed** vs **known** causes (evaluated separately when diagnosis pipeline is wired; placeholder metrics in OR-only slice).

## Design

- Seeds: 40 CRN seeds (configurable); weeks=8 for evaluation.
- Endpoints: total profit, cash collected, refusal-weighted profit, stockout proxy.
- Analysis: paired differences per seed, percentile bootstrap 95% CI, Bretz step-down on family 1.

## Deviations log

- Engine B was corrected after the first results had been seen. Seeds, weeks, baselines, margin and statistics are unchanged. See `docs/decisions/member1-optimizer-remediation.md`.
- Runs use `use_mpc=False`, so B is the single-week MILP.