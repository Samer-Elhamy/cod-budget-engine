"""Offline, ground-truth-isolated lexical knowledge base for COD playbooks."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from kb.loader import PLAYBOOKS_DIR_ENV, configured_playbooks_dir
from kb.models import ALLOWED_STATUSES, KbDocument, SearchHit
from kb.search import DEFAULT_MIN_SCORE, MAX_RESULTS, KbIndex, build_index, search as _search, search_with_audit

KB_ENABLED_ENV = "COD_KB_ENABLED"
MAX_EXCERPT_CHARS = 400

__all__ = [
    "ALLOWED_STATUSES",
    "DEFAULT_MIN_SCORE",
    "KB_ENABLED_ENV",
    "MAX_EXCERPT_CHARS",
    "MAX_RESULTS",
    "PLAYBOOKS_DIR_ENV",
    "KbDocument",
    "KbIndex",
    "SearchHit",
    "format_hits_for_prompt",
    "is_kb_enabled",
    "reload_index",
    "retrieve_for_agent",
    "search",
    "search_with_audit",
]

_index: KbIndex | None = None
_index_dir: Path | None = None


def is_kb_enabled() -> bool:
    """Feature flag for agent KB retrieval (OFF by default)."""
    raw = os.environ.get(KB_ENABLED_ENV, "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _ensure_index() -> KbIndex:
    global _index, _index_dir
    current_dir = configured_playbooks_dir()
    if _index is None or _index_dir != current_dir:
        _index = build_index()
        _index_dir = current_dir
    return _index


def reload_index() -> int:
    """Rebuild the in-memory index from ``kb/playbooks/`` (or ``COD_KB_PLAYBOOKS_DIR``)."""
    global _index, _index_dir
    current_dir = configured_playbooks_dir()
    _index = build_index()
    _index_dir = current_dir
    return len(_index.documents)


def search(
    query: str,
    k: int = MAX_RESULTS,
    *,
    min_score: float = DEFAULT_MIN_SCORE,
) -> list[SearchHit]:
    """Deterministic lexical search capped at MAX_RESULTS safe approved hits (no embeddings)."""
    return _search(_ensure_index(), query, k=k, min_score=min_score, approved_only=True)


def format_hits_for_prompt(hits: list[SearchHit]) -> list[dict[str, Any]]:
    """Serialize hits as qualitative supporting context (never store facts/KPIs)."""
    formatted: list[dict[str, Any]] = []
    for hit in hits[:MAX_RESULTS]:
        doc = hit.document
        formatted.append(
            {
                "doc_id": doc.doc_id,
                "kind": doc.kind,
                "title": doc.title,
                "excerpt": doc.text[:MAX_EXCERPT_CHARS],
                "source_ref": doc.source_ref,
                "license": doc.license,
                "note": "supporting_guidance_only_not_store_facts",
            }
        )
    return formatted


def retrieve_for_agent(
    query: str,
    *,
    k: int = MAX_RESULTS,
    min_score: float = DEFAULT_MIN_SCORE,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Retrieve bounded, safe, approved, source-tagged KB context for agent prompt fencing."""
    hits, audit_flags = search_with_audit(_ensure_index(), query, k=k, min_score=min_score, approved_only=True)
    return format_hits_for_prompt(hits), audit_flags
