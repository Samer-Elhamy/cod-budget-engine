# D0 diagnosis contract

## Supervisor decision

D0 is a deterministic, zero-token rules engine. Its current inputs are observed store metrics, so its output is a symptom diagnosis, not a root-cause diagnosis.

Examples of D0 symptom IDs:

- `reject_rate_up`
- `profit_drop`
- `low_roas`
- `cash_pressure`
- `unknown`

Simulator labels such as `courier_delay_refusal`, `creative_fatigue`, and `tracking_break` describe underlying root causes. They are not interchangeable with D0 symptom IDs.

## Evaluation rule

- Do not compare D0 symptom IDs directly with simulator root-cause IDs.
- Do not report the taxonomy mismatch as 0.0 accuracy.
- Root-cause accuracy remains `NOT_EVALUABLE` until a supervisor approves an independently validated mapping and annotation protocol.
- Symptom accuracy remains `NOT_EVALUABLE` until independent symptom-level ground truth exists.
- Do not open sealed cause data in the D0 evaluation command.

## Threshold policy

The existing D0 thresholds remain unchanged while the simulator correction is validated. Revisit thresholds only after the OR/simulator owner reruns the known-cause and no-cause control evaluation and the supervisor reviews those results. Do not tune thresholds against sealed evaluation data.

## Output metadata

D0 responses set top-level `diagnosis_level: "symptom"` and each ranked label sets `label_level: "symptom"`. Root-cause-producing modes should identify their output level explicitly.
