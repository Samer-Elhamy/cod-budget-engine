# Repair review items

This branch fixes issues that can be changed without guessing at domain semantics. The following items remain open for review with their component owners.

## Core optimizer

The current core/milp.py snapshot documents a profit-maximization objective while its coefficient construction and expected-profit reporting use sign inversions. Do not change it until the Core owner agrees the units and sign convention and adds a small hand-calculated optimization fixture that verifies both the selected decision and reported profit.

## Simulator economics

sim/engine.py has three items that need a domain-level decision before changing outcomes:

- The order pipeline builds daily demand and conversion signals, then divides their combination by days_per_week before sampling daily orders. Confirm whether each component is a daily or weekly quantity.
- margin_unit already weights by refusal probability but is multiplied by delivered orders. Confirm whether the intended accounting unit is total orders, delivered orders, or separately observed delivered/refused orders.
- eff_demand applies the core-size stockout penalty but is not consumed by the order calculation. Decide whether stockout loss is meant to be represented by this multiplier or by the later inventory-level lost-sale logic, not both.

Do not tune simulator parameters just to improve diagnosis scores. First lock the intended units and accounting identities with deterministic tests.

## D0 threshold calibration

The current low-ROAS rule triggers whenever ROAS is below 1.2. The No-cause baseline scenarios also produce ROAS values around 0.42–0.60, so this threshold does not distinguish an injected root cause from the simulator's ordinary baseline. It remains unchanged until the expected healthy ROAS range and the intended distinction between a metric symptom and a root cause are agreed and covered by scenario fixtures.

## Diagnosis evaluation

The simulator ground truth is expressed as root-cause IDs. D0 currently emits metric-symptom IDs. A numeric score between those sets is invalid until a reviewed mapping and scenario fixtures establish which symptoms each root cause should produce. The evaluator now makes that limitation explicit rather than publishing misleading precision and recall.
