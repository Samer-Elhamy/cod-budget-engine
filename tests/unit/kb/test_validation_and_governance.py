"""Focused tests for KB strict validation and approval governance (Step 1).

Uses synthetic fixtures only — no operational playbook content, no real approval
identities, no simulator files, and no sealed data.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import kb
from kb.loader import load_documents, load_playbook_file
from kb.models import ALLOWED_STATUSES, KbDocument
from kb.search import build_index, search, search_with_audit


def _base_entry(**overrides) -> dict:
    entry = {
        "doc_id": "syn-gov-1",
        "kind": "checklist",
        "title": "Synthetic governance checklist",
        "text": "Synthetic guidance for courier dispatch review.",
        "source_ref": "synthetic://unit-test/governance",
        "license": "CC0-1.0",
        "tags": ["courier", "dispatch"],
        "metadata": {"category": "synthetic"},
    }
    entry.update(overrides)
    return entry


def _write(path: Path, entries: list[dict]) -> Path:
    path.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    return path


def test_default_kb_enabled_flag_remains_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("COD_KB_ENABLED", raising=False)
    assert kb.is_kb_enabled() is False


@pytest.mark.parametrize(
    "bad_entry",
    [
        _base_entry(related_known_cause="creative_fatigue"),
        _base_entry(RELATED_KNOWN_CAUSE="price_change"),
        _base_entry(metadata={"related_known_cause": "tracking_break"}),
        _base_entry(metadata={"nested": {"related_known_cause": "courier_delay_refusal"}}),
        _base_entry(metadata={"items": [{"related_known_cause": "competitor_discount"}]}),
    ],
)
def test_loader_rejects_related_known_cause_top_level_and_nested(tmp_path: Path, bad_entry: dict) -> None:
    p = _write(tmp_path / "forbidden_cause.json", [bad_entry])
    with pytest.raises(ValueError, match="(?i)related_known_cause"):
        load_playbook_file(p)


@pytest.mark.parametrize("bad_field", ["approved", "extra_note", "author_email", "typo_status"])
def test_loader_rejects_unknown_top_level_fields(tmp_path: Path, bad_field: str) -> None:
    p = _write(tmp_path / f"unknown_{bad_field}.json", [_base_entry(**{bad_field: "x"})])
    with pytest.raises(ValueError, match="Unknown KB document field"):
        load_playbook_file(p)


@pytest.mark.parametrize("bad_tags", ["courier", 123, {"a": 1}, None, [""], ["   "], [123], ["ok", None]])
def test_loader_rejects_invalid_tags_types(tmp_path: Path, bad_tags) -> None:
    p = _write(tmp_path / "bad_tags.json", [_base_entry(tags=bad_tags)])
    with pytest.raises(ValueError, match="tags"):
        load_playbook_file(p)


@pytest.mark.parametrize("bad_metadata", ["text", ["a"], 123, None, True])
def test_loader_rejects_invalid_metadata_types(tmp_path: Path, bad_metadata) -> None:
    p = _write(tmp_path / "bad_meta.json", [_base_entry(metadata=bad_metadata)])
    with pytest.raises(ValueError, match="metadata"):
        load_playbook_file(p)


def test_missing_status_defaults_to_draft_and_is_not_approved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "missing_status.json", [_base_entry()])
    all_docs = load_documents(tmp_path)
    assert len(all_docs) == 1
    assert all_docs[0].status == "draft"
    assert all_docs[0].is_approved is False
    assert load_documents(tmp_path, approved_only=True) == []

    monkeypatch.setenv("COD_KB_PLAYBOOKS_DIR", str(tmp_path))
    assert kb.reload_index() == 0
    assert kb.search("courier dispatch") == []
    assert kb.retrieve_for_agent("courier dispatch") == ([], [])


@pytest.mark.parametrize("bad_status", ["", "   ", "active", "published", "live", 123, True])
def test_loader_rejects_invalid_status_values(tmp_path: Path, bad_status) -> None:
    p = _write(tmp_path / "bad_status.json", [_base_entry(status=bad_status)])
    with pytest.raises(ValueError, match="status"):
        load_playbook_file(p)


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"status": "approved"}, "approved_by"),
        ({"status": "approved", "approved_by": "   ", "approved_at": "2026-01-01"}, "approved_by"),
        ({"status": "approved", "approved_by": "synthetic-reviewer"}, "approved_at"),
        ({"status": "approved", "approved_by": "synthetic-reviewer", "approved_at": "not-a-date"}, "ISO-8601"),
        ({"status": "approved", "approved_by": "synthetic-reviewer", "approved_at": "2026-13-45"}, "ISO-8601"),
        ({"status": "approved", "approved_by": "synthetic-reviewer", "approved_at": "2026-01-01", "version": "  "}, "version"),
        ({"status": "draft", "approved_at": "yesterday"}, "ISO-8601"),
    ],
)
def test_approval_metadata_enforced_strictly(tmp_path: Path, overrides: dict, match: str) -> None:
    p = _write(tmp_path / "bad_approval.json", [_base_entry(**overrides)])
    with pytest.raises(ValueError, match=match):
        load_playbook_file(p)


def test_only_explicitly_approved_documents_returned_in_production_retrieval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert ALLOWED_STATUSES == frozenset({"draft", "pending_review", "approved", "deprecated"})
    entries = [
        _base_entry(doc_id="syn-draft", status="draft"),
        _base_entry(doc_id="syn-pending", status="pending_review"),
        _base_entry(doc_id="syn-deprecated", status="deprecated"),
        _base_entry(
            doc_id="syn-approved-date",
            status="approved",
            version="1.0.0",
            approved_by="synthetic-reviewer",
            approved_at="2026-01-01",
        ),
        _base_entry(
            doc_id="syn-approved-ts",
            status="approved",
            version="1.1.0",
            approved_by="synthetic-reviewer",
            approved_at="2026-01-01T12:30:00Z",
        ),
    ]
    _write(tmp_path / "mixed.json", entries)

    # load_documents() validates all entries (for linting/review); approved_only filters strictly.
    assert len(load_documents(tmp_path)) == 5
    approved_ids = [d.doc_id for d in load_documents(tmp_path, approved_only=True)]
    assert approved_ids == ["syn-approved-date", "syn-approved-ts"]

    monkeypatch.setenv("COD_KB_PLAYBOOKS_DIR", str(tmp_path))
    assert kb.reload_index() == 2
    hits = kb.search("courier dispatch", k=10)
    assert [h.document.doc_id for h in hits] == ["syn-approved-date", "syn-approved-ts"]

    # Direct build_index() bypassing loader STILL blocks unapproved documents by default!
    draft_doc = KbDocument(
        doc_id="syn-direct-draft",
        kind="checklist",
        title="Courier dispatch draft",
        text="Unapproved draft about courier dispatch.",
        source_ref="synthetic://unit-test/draft",
        license="CC0-1.0",
        status="draft",
    )
    direct_idx = build_index([draft_doc])
    assert search(direct_idx, "courier dispatch") == []
    assert search_with_audit(direct_idx, "courier dispatch") == ([], [])
    assert len(search(direct_idx, "courier dispatch", approved_only=False)) == 1
