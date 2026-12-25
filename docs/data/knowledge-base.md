# Local knowledge base (`kb/`)

Small **offline** retrieval index for agent diagnosis and planning hints on the **demo** Egyptian COD apparel store. Built only from files already in this repository — **no external datasets were downloaded** (see `docs/data/dataset-search.md` for why public datasets were not pulled in this turn).

## What it contains

| Document kind | Source | Purpose |
|---------------|--------|---------|
| `weekly_product_outcome` | `sim/seed_demo.json` → `history[]` | Weekly spend, funnel, revenue, `size_sales`, refusal rate, heuristic allocation reason |
| `refusal_case` | History rows with high `refused` / refusal rate | COD refusal retrieval (e.g. courier delay scenarios) |
| `stockout_case` | Product `core_sizes` + inventory snapshot + size-mix heuristics | Size stockout pressure (links to sim `size_stockout_pressure`) |
| `allocation_reason` | Heuristic mapping from outcomes → `core.reasons` templates | Arabic `reason_ar` snippets per week/product/ad set |
| `known_cause` | `sim/causes_known.json` | Ground-truth sim families (creative fatigue, courier delay, competitor discount, …) |
| `allocation_reason_template` | `core/reasons.py` templates | Full catalog of MILP/baseline reason codes |

## What it does **not** prove

- **Not** evidence of real Meta ad performance or real Egyptian merchant behavior.
- **Not** causal attribution: heuristic allocation reasons are **templates**, not logged decisions from production MILP runs.
- **Not** per-week inventory replay: `seed_demo.json` exposes **current** `products[].sizes`; stockout notes are heuristic against that snapshot plus weekly `size_sales`.
- **Does not** replace `sim/causes_sealed.json` evaluation or PyMC/MILP training data described in `contracts/state.schema.json`.

External Kaggle/HF datasets listed in `dataset-search.md` were **not** ingested; Kaggle CLI/Python client issues were not fixed for this deliverable.

## Query API

From the repo root (Python 3.12+):

```python
from kb import search, reload_index

reload_index()  # optional; first search auto-loads
hits = search("تأخير الشحن رفض", k=5)
for h in hits:
    print(h.score, h.document.kind, h.document.title)
    print(h.document.text[:200], "...")
```

Lexical search only: token overlap with light IDF weighting. **No** embeddings API, **no** network calls.

## Tests

```powershell
pytest tests/unit/kb -q
```

## Files

- `kb/loader.py` — document construction
- `kb/search.py` — index + `search`
- `kb/__init__.py` — `search(query, k=5)` entrypoint