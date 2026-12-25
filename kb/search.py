"""Offline lexical search (TF-weighted term overlap, no embeddings)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from kb.loader import load_default_documents
from kb.models import KbDocument, SearchHit
from kb.tokenize import tokenize


@dataclass
class KbIndex:
    documents: list[KbDocument]
    df: dict[str, int]
    doc_tokens: list[list[str]]


def build_index(
    documents: list[KbDocument] | None = None,
) -> KbIndex:
    docs = documents if documents is not None else load_default_documents()
    doc_tokens: list[list[str]] = []
    df: dict[str, int] = {}
    for doc in docs:
        toks = tokenize(f"{doc.title} {doc.text}")
        doc_tokens.append(toks)
        for term in set(toks):
            df[term] = df.get(term, 0) + 1
    return KbIndex(documents=docs, df=df, doc_tokens=doc_tokens)


def _score_query(index: KbIndex, doc_idx: int, query_terms: list[str]) -> float:
    if not query_terms:
        return 0.0
    toks = index.doc_tokens[doc_idx]
    if not toks:
        return 0.0
    n_docs = len(index.documents)
    tf: dict[str, int] = {}
    for t in toks:
        tf[t] = tf.get(t, 0) + 1
    title_toks = set(tokenize(index.documents[doc_idx].title))
    score = 0.0
    for q in query_terms:
        if q not in tf:
            continue
        idf = math.log((n_docs + 1) / (index.df.get(q, 0) + 1)) + 1.0
        score += (1.0 + math.log(1.0 + tf[q])) * idf
        if q in title_toks:
            score += 0.5 * idf
    return score


def search(index: KbIndex, query: str, k: int = 5) -> list[SearchHit]:
    terms = tokenize(query)
    if not terms:
        return []
    scored: list[SearchHit] = []
    for i, doc in enumerate(index.documents):
        s = _score_query(index, i, terms)
        if s > 0:
            scored.append(SearchHit(document=doc, score=s))
    scored.sort(key=lambda h: (-h.score, h.document.doc_id))
    return scored[:k]