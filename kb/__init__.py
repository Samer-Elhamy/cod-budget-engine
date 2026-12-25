"""Offline lexical knowledge base for demo store history and sim causes."""

from __future__ import annotations

from kb.models import SearchHit
from kb.search import build_index, search as _search

__all__ = ["SearchHit", "search", "reload_index"]

_index = None


def reload_index() -> int:
    """Rebuild the in-memory index from repo demo files. Returns document count."""
    global _index
    _index = build_index()
    return len(_index.documents)


def search(query: str, k: int = 5) -> list[SearchHit]:
    """Lexical search over the default demo knowledge base (no embeddings)."""
    global _index
    if _index is None:
        _index = build_index()
    return _search(_index, query, k=k)