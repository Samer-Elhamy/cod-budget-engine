"""Offline deterministic lexical search with PII scrubbing and prompt-injection quarantine."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from agents import guard
from kb.loader import load_default_documents, scrub_source_ref
from kb.models import KbDocument, SearchHit
from kb.tokenize import tokenize
from privacy.scrub import scrub_text

MAX_RESULTS = 2
DEFAULT_MIN_SCORE = 0.5


@dataclass
class KbIndex:
    documents: list[KbDocument]
    df: dict[str, int]
    doc_tokens: list[list[str]]
    doc_title_tokens: list[set[str]]


def _scrub_value(value: object) -> object:
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, list):
        return [_scrub_value(v) for v in value]
    if isinstance(value, dict):
        return {k: _scrub_value(v) for k, v in value.items()}
    return value


def _sanitize_document(doc: KbDocument) -> KbDocument:
    """Validate and PII-scrub all text fields of a document before indexing."""
    doc.validate()
    return replace(
        doc,
        title=scrub_text(doc.title),
        text=scrub_text(doc.text),
        source_ref=scrub_source_ref(doc.source_ref),
        tags=tuple(scrub_text(t) for t in doc.tags),
        metadata=_scrub_value(dict(doc.metadata)) if doc.metadata else {},
    )


def build_index(
    documents: list[KbDocument] | None = None,
) -> KbIndex:
    raw_docs = documents if documents is not None else load_default_documents()
    docs = sorted((_sanitize_document(d) for d in raw_docs), key=lambda d: d.doc_id)
    doc_tokens: list[list[str]] = []
    doc_title_tokens: list[set[str]] = []
    df: dict[str, int] = {}
    for doc in docs:
        tag_text = " ".join(doc.tags)
        toks = tokenize(f"{doc.title} {doc.text} {tag_text}")
        doc_tokens.append(toks)
        doc_title_tokens.append(set(tokenize(doc.title)))
        for term in set(toks):
            df[term] = df.get(term, 0) + 1
    return KbIndex(
        documents=docs,
        df=df,
        doc_tokens=doc_tokens,
        doc_title_tokens=doc_title_tokens,
    )


def _score_query(
    index: KbIndex,
    doc_idx: int,
    query_terms: list[str],
) -> tuple[float, tuple[str, ...]]:
    if not query_terms:
        return 0.0, ()
    toks = index.doc_tokens[doc_idx]
    if not toks:
        return 0.0, ()
    n_docs = len(index.documents)
    tf: dict[str, int] = {}
    for t in toks:
        tf[t] = tf.get(t, 0) + 1
    title_toks = index.doc_title_tokens[doc_idx]
    score = 0.0
    matched: list[str] = []
    for q in dict.fromkeys(query_terms):
        if q not in tf:
            continue
        matched.append(q)
        idf = math.log((n_docs + 1) / (index.df.get(q, 0) + 1)) + 1.0
        score += (1.0 + math.log(1.0 + tf[q])) * idf
        if q in title_toks:
            score += 0.5 * idf
    return score, tuple(matched)


def _inspect_hit_for_injection(doc: KbDocument) -> list[str]:
    """Fail-closed injection scan across document title, text, and metadata."""
    flags: list[str] = []
    for field_name, value in (("title", doc.title), ("text", doc.text), ("source_ref", doc.source_ref)):
        res = guard.check(value)
        if not res.get("safe", False):
            flags.append(f"kb:{doc.doc_id}:{field_name}:guard_blocked")
        _, san_flags = guard.sanitize_untrusted_data(value, path=f"kb:{doc.doc_id}.{field_name}")
        flags.extend(san_flags)
    if doc.tags:
        for idx, tag in enumerate(doc.tags):
            res = guard.check(tag)
            if not res.get("safe", False):
                flags.append(f"kb:{doc.doc_id}:tags[{idx}]:guard_blocked")
            _, tag_flags = guard.sanitize_untrusted_data(tag, path=f"kb:{doc.doc_id}.tags[{idx}]")
            flags.extend(tag_flags)
    if doc.metadata:
        _, meta_flags = guard.sanitize_untrusted_data(doc.metadata, path=f"kb:{doc.doc_id}.metadata")
        flags.extend(meta_flags)
    return flags


def _scrub_doc_for_retrieval(doc: KbDocument) -> KbDocument:
    """Defense-in-depth PII scrubbing at retrieval time."""
    return replace(
        doc,
        title=scrub_text(doc.title),
        text=scrub_text(doc.text),
        source_ref=scrub_source_ref(doc.source_ref),
        tags=tuple(scrub_text(t) for t in doc.tags),
        metadata=_scrub_value(dict(doc.metadata)) if doc.metadata else {},
    )


def search_with_audit(
    index: KbIndex,
    query: str,
    k: int = MAX_RESULTS,
    *,
    min_score: float = DEFAULT_MIN_SCORE,
    approved_only: bool = True,
) -> tuple[list[SearchHit], list[str]]:
    """Deterministic lexical search capped at MAX_RESULTS with approval gate and injection quarantine."""
    effective_k = max(0, min(int(k), MAX_RESULTS))
    if effective_k == 0 or not index.documents:
        return [], []
    terms = tokenize(query)
    if not terms:
        return [], []

    candidates: list[SearchHit] = []
    audit_flags: list[str] = []
    for i, doc in enumerate(index.documents):
        if approved_only and not doc.is_approved:
            continue
        score, matched = _score_query(index, i, terms)
        if score <= 0.0 or score < min_score:
            continue
        inj_flags = _inspect_hit_for_injection(doc)
        if inj_flags:
            audit_flags.extend(inj_flags)
            continue
        safe_doc = _scrub_doc_for_retrieval(doc)
        candidates.append(
            SearchHit(
                document=safe_doc,
                score=score,
                matched_terms=matched,
                injection_flags=(),
            )
        )
    candidates.sort(key=lambda h: (-round(h.score, 9), h.document.doc_id))
    return candidates[:effective_k], audit_flags


def search(
    index: KbIndex,
    query: str,
    k: int = MAX_RESULTS,
    *,
    min_score: float = DEFAULT_MIN_SCORE,
    approved_only: bool = True,
) -> list[SearchHit]:
    """Deterministic lexical search returning at most MAX_RESULTS safe approved hits."""
    hits, _ = search_with_audit(index, query, k=k, min_score=min_score, approved_only=approved_only)
    return hits
