# Contracts (JSON Schema draft 2020-12)

Stable API shapes for ingest, planning, diagnosis, and experiments.

| File | Name | Purpose |
|------|------|---------|
| `state.schema.json` | `state` | Weekly store snapshot (budget, cash, ad sets, products, history, attribution). |
| `decision.schema.json` | `decision` | Planner output (allocations, discounts, rotations, validator, expected KPIs). |
| `constraints.schema.json` | `constraints` | Client/operator limits (change caps, cash floor, pins, discounts). |
| `causes.schema.json` | `causes` | List of simulator/diagnosis cause definitions. |
| `diagnosis.schema.json` | `diagnosis` | Agent diagnosis artifact (ranked causes, code numbers, tokens). |

## Python validation

```python
from contracts import validate

validate("state", state_dict)  # raises jsonschema.ValidationError on failure
```

Schema names: `state`, `decision`, `constraints`, `causes`, `diagnosis`.