# Local knowledge base (`kb/`)

Offline, ground-truth-isolated lexical retrieval index for **separately authored** COD playbooks and checklists. No embeddings API, no external downloads, no database dependency, and **no simulator or ground-truth files**.

> **Content status:** No operational playbook content has been authored or approved yet. `kb/playbooks/` is currently absent/empty in `integrate/member3` (when missing or empty, `load_documents()` returns `[]`).

---

## Architecture & Retrieval

1. **Path firewall & loader (`kb/loader.py`):**
   - Loads `*.json` files from `kb/playbooks/` (or `COD_KB_PLAYBOOKS_DIR` when explicitly set).
   - Accepts either a JSON array `[...]` or `{"documents": [...]}`.
   - `validate_kb_path()` rejects `sim/` path segments and paths containing `causes_known`, `causes_sealed`, `seed_demo`, or `sealed` (including through symlinks).
   - Rejects duplicate `doc_id` values across files and sorts deterministically by `doc_id`.
2. **Arabic + Latin normalization (`kb/tokenize.py`):**
   - Strips invisible/bidi/tatweel characters and Arabic diacritics.
   - Unifies Arabic and Persian letter variants (`آ/أ/إ/ٱ → ا`, `ى → ي`, `ة → ه`, `ؤ → و`, `ئ → ي`, `ی → ي`, `ک → ك`).
   - Normalizes Arabic-Indic digits (`٠-٩` / `۰-۹` → `0-9`), removes AR/EN stopwords, and applies light Arabic prefix stripping (`وال/بال/فال/كال/لال/ال/لل`, `و/ف/ب/ل`).
3. **Deterministic bounded search & safety (`kb/search.py`):**
   - TF-IDF-style lexical scoring over `title + text + tags`, with a `+0.5 * idf` boost for title matches.
   - Hard cap `MAX_RESULTS = 2`, minimum threshold `DEFAULT_MIN_SCORE = 0.5`, tie-break `(-round(score, 9), doc_id)`.
   - Irrelevant, empty, or stopword-only queries return `[]`.
   - **PII scrubbing (`privacy.scrub_text` / `scrub_source_ref`):** applied at both load/index time and retrieval time. URL query strings and surrounding prose are scrubbed; unredacted email, phone, or national ID surviving inside a `source_ref` URL path is rejected at load.
   - **Prompt-injection quarantine (`agents.guard`):** every candidate hit is checked via `guard.check()` and `guard.sanitize_untrusted_data()` across `title`, `text`, `source_ref`, `tags`, and `metadata`. Flagged hits are dropped and recorded in `audit_flags` (`search_with_audit`).
4. **In-memory index caching (`kb/__init__.py`):**
   - `_ensure_index()` caches the loaded `KbIndex` in memory and rebuilds automatically only when `COD_KB_PLAYBOOKS_DIR` changes. Call `reload_index()` after editing files on disk.

---

## Document Schema & Strict Validation (`kb/models.py`, `kb/loader.py`)

### Supported `kind` values
- `playbook` (default if `kind` is omitted/`null` in JSON)
- `checklist`
- `glossary`
- `guideline`
- `kind="known_cause"` (and any other value) is **rejected**.

### Allowed top-level JSON fields
`doc_id`, `kind`, `title`, `text`, `source_ref`, `license`, `language`, `tags`, `metadata`, `status`, `version`, `approved_by`, `approved_at`.

### Validation rules
- **Mandatory non-empty strings:** `doc_id`, `kind`, `title`, `text`, `source_ref`, `license`, `language` (`language` defaults to `"ar"` when omitted/empty in JSON).
- **Unknown top-level fields:** rejected with `ValueError`.
- **Forbidden `related_known_cause`:** rejected at the top level (case-insensitive) and recursively inside nested `metadata` dicts/lists.
- **Strict `tags`:** must be a list/tuple of non-empty strings in JSON (`tuple[str, ...]` on `KbDocument`). Non-list values, empty strings, or non-string items are rejected instead of silently coerced.
- **Strict `metadata`:** must be a JSON object (`dict`). Invalid types are rejected instead of silently coerced.
- **Optional `version`:** when provided (not `null`), must be a non-empty string.
- **Optional `approved_by` / `approved_at`:** when provided (not `null`), `approved_by` must be a non-empty string and `approved_at` must be a valid ISO-8601 date or datetime string (`YYYY-MM-DD` or ISO datetime, including trailing `Z`).

---

## Approval Governance

### Supported `status` values (`ALLOWED_STATUSES`)
- `draft` (default when `status` is omitted or `null` — missing status **never** implies approval)
- `pending_review`
- `approved`
- `deprecated`

Any other or non-string `status` value raises `ValueError`.

### Approval requirements & approved-only retrieval
- A document with `status="approved"` **must** supply both non-empty `approved_by` and a valid ISO-8601 `approved_at`; otherwise validation raises `ValueError`.
- `load_documents()` validates all entries (so drafts can be linted/reviewed) and supports `approved_only=True`.
- Production retrieval defaults to **approved documents only** (`approved_only=True`):
  - `kb.loader.load_default_documents()`
  - `kb.search()` and `kb.retrieve_for_agent()`
  - `kb.search.search()` and `kb.search.search_with_audit()` (defense-in-depth even when unapproved `KbDocument` instances are passed directly to `build_index()`).

---

## Feature Flag & Agent Integration

- **Feature flag:** `COD_KB_ENABLED` — **defaults to `"0"` (OFF)**. `kb.is_kb_enabled()` accepts `1`, `true`, `yes`, or `on` (case-insensitive).
- **Diagnostician prompt context (`agents/roles/base.py`):**
  - Invoked only when `role == "diagnostician"` and `COD_KB_ENABLED` is enabled.
  - Excerpts returned by `kb.format_hits_for_prompt()` are truncated to `MAX_EXCERPT_CHARS = 400`, include `doc_id`, `kind`, `title`, `excerpt`, `source_ref`, `license`, and `"note": "supporting_guidance_only_not_store_facts"`, and are fenced inside `guard.wrap_untrusted("state_and_tools", data_payload)` under `"kb_references"`.
  - KB content is **never** passed to `number_guard.build_evidence_index()`. KPIs, calculations, and budget numbers must come strictly from engine tools.
  - Adding KB snippets **increases** input characters/tokens; it does not reduce token consumption.
- **Triage & L0 routing eligibility (`agents/taxonomy.py`, `agents/team.py`):**
  - `match_predefined_case()` calls `kb.search(question, k=1)` only when `COD_KB_ENABLED` is enabled.
  - `L0_ELIGIBLE_KB_KINDS = frozenset({"playbook", "checklist"})`.
  - Only approved `playbook` and `checklist` documents can trigger a KB-based `L1 → L0` short-circuit on a single-signal non-severe query.
  - Approved `glossary` and `guideline` matches remain visible in telemetry (`kb_hits`, `kb_doc_ids`, `kb_kinds`, reason `"kb_match"`), with `l0_eligible_kb_doc_ids=[]`, and **never** downgrade `L1` to `L0`.
  - **`L2` and `L3` routing remain unchanged** and are never downgraded by any KB hit regardless of `kind`.
  - Relevant triage telemetry fields:
    - `kb_hits` (returned by `match_predefined_case()` in `agents/taxonomy.py`; LLM step traces in `agents/roles/base.py` also record `kb_hits`, `kb_chars`, `kb_enabled`, and `kb_injection_flags`)
    - `kb_doc_ids` (propagated into `agent_trace[0]` via `agents/team.py`)
    - `kb_kinds` (propagated into `agent_trace[0]` via `agents/team.py`)
    - `l0_eligible_kb_doc_ids` (propagated into `agent_trace[0]` via `agents/team.py`)
    - `triage_reasons` (`"kb_match"` for any approved hit; `"kb_l0_eligible"` when eligible)

---

## Current Limitations

- **No operational playbook content exists yet:** no real COD playbooks have been authored, sourced, licensed, or approved; `kb/playbooks/` is empty/absent.
- **No synonym or deep morphological stemming:** `kb/tokenize.py` performs light prefix stripping only (e.g., Arabic broken plurals and synonyms are not expanded).
- **Fixed excerpt truncation:** `format_hits_for_prompt()` slices `doc.text[:400]` directly without a dedicated `summary` field or sentence-boundary truncation.
- **Tags omitted from prompt payload:** `tags` are indexed for search but not included in `format_hits_for_prompt()`.
- **Manual reload on file changes:** `_ensure_index()` does not watch files on disk; call `reload_index()` after modifying playbook JSON files.
- **No `L0` excerpt display:** when `auto_escalate=True` short-circuits to `L0` due to an eligible `playbook`/`checklist`, `agent_trace[0]` logs `kb_doc_ids`, while the returned `causes_ranked` stays `unknown` with D0's recommendation text (KB excerpt text is not surfaced in the `L0` response body).
- **No standalone JSON Schema under `contracts/`:** validation is enforced in Python (`kb/models.py` and `kb/loader.py`).

---

## Query API

```python
from kb import reload_index, retrieve_for_agent, search, search_with_audit

reload_index()
hits = search("تاخير الشحن رفض", k=2)  # approved only, capped at MAX_RESULTS = 2
prompt_refs, audit_flags = retrieve_for_agent("تاخير الشحن رفض", k=2)
```

---

## Tests

```bash
env GATEWAY_FAKE_ONLY=1 .venv/bin/pytest tests/unit/kb -v
```
