# Local knowledge base (`kb/`)

Offline, ground-truth-isolated lexical retrieval index for **separately authored** COD playbooks and checklists. No embeddings API, no external downloads, and **no simulator or ground-truth files**.

## Ground-truth isolation

- `sim/causes_known.json`, `sim/causes_sealed.json`, `sim/seed_demo.json`, and any path under `sim/` or containing `sealed` are **rejected** by `kb.loader.validate_kb_path()` (including through symlinks).
- `kb/loader.py` loads only validated JSON files from `kb/playbooks/` (or `COD_KB_PLAYBOOKS_DIR` when explicitly set for tests/local use).
- `kb/playbooks/` is intentionally **empty** until approved, separately authored playbooks (with verified sources and licenses) are provided.
- `related_known_cause` and `kind="known_cause"` are forbidden.

## Quality & safety controls

- **Arabic + Latin normalization (`kb/tokenize.py`):** strips invisible/bidi/tatweel/diacritics, unifies Arabic letters (`آ/أ/إ/ٱ → ا`, `ى → ي`, `ة → ه`, `ؤ → و`, `ئ → ي`), normalizes Arabic-Indic digits (`٠-٩` / `۰-۹` → `0-9`), drops AR/EN stopwords, and applies light Arabic prefix stripping.
- **Mandatory provenance (`kb/models.py`):** every `KbDocument` must provide non-empty `doc_id`, `kind`, `title`, `text`, `source_ref`, and `license`. Allowed kinds: `playbook`, `checklist`, `glossary`, `guideline`.
- **PII scrubbing (`privacy.scrub_text`):** applied at both load/index time and retrieval time.
- **Prompt-injection quarantine (`agents.guard`):** every candidate hit is checked via `guard.check()` and `guard.sanitize_untrusted_data()`. Flagged entries are **dropped** and reported in `audit_flags` (`search_with_audit`).
- **Deterministic & bounded search (`kb/search.py`):** documents sorted by `doc_id`, tie-break `(-round(score, 9), doc_id)`, hard cap `MAX_RESULTS = 2`, and `DEFAULT_MIN_SCORE = 0.5` so irrelevant/empty/stopword queries return `[]`.

## Agent integration (OFF by default)

- Integrated **only** in `agents/roles/base.py` for `role == "diagnostician"` when `COD_KB_ENABLED=1` (`kb.is_kb_enabled()`, default `"0"`).
- Retrieved excerpts are placed **inside** `guard.wrap_untrusted("state_and_tools", data_payload)` under `"kb_references"`, marked `"note": "supporting_guidance_only_not_store_facts"`.
- KB content is **never** passed to `number_guard.build_evidence_index()`. KPIs, calculations, and budget numbers must come strictly from engine tools.
- Adding KB snippets **increases** input characters/tokens; it does not reduce token consumption.

## Query API

```python
from kb import reload_index, search, search_with_audit

reload_index()
hits = search("تاخير الشحن رفض", k=2)  # capped at MAX_RESULTS = 2
```

## Tests

```bash
env GATEWAY_FAKE_ONLY=1 .venv/bin/pytest tests/unit/kb -v
```
